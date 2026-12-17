"""Environment setup must not rely on the developer's Python, network or browser."""

from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_skill import ROOT
from metrics import preflight
import setup_env as setup


class RuntimeChecks(unittest.TestCase):
    def test_unsupported_python_stops_before_native_imports(self):
        for version in ((3, 9), (3, 10), (3, 13)):
            with self.subTest(version=version), patch.object(
                sys, "version_info", version
            ), patch.object(preflight, "libraries") as native:
                report = preflight.probe()
                self.assertFalse(report["runtime_ready"])
                self.assertEqual(report["checks"][0]["status"], "error")
                self.assertIn("3.12", report["checks"][0]["detail"])
                self.assertEqual(report["repair"], [])
                native.assert_not_called()

    def test_requirements_follow_manifest_ranges(self):
        for spec in preflight.requirements():
            name, minimum, upper = preflight.parse_requirement(spec)
            preflight.check_release(spec, minimum)
            for bad in ("0.0", upper + ".0", minimum + "rc1", "not a version"):
                with self.assertRaisesRegex(ValueError, name):
                    preflight.check_release(spec, bad)
        with self.assertRaises(ValueError):
            preflight.parse_requirement("--index-url https://example.invalid")

    def test_installed_but_unsupported_release(self):
        original = preflight.metadata.version
        with patch.object(
            preflight.metadata,
            "version",
            side_effect=lambda n: "9.0" if n == "Pillow" else original(n),
        ):
            report = preflight.probe()
        self.assertEqual(["requirements"], report["repair"])
        self.assertIn("Pillow>=10,<14，实际 9.0", str(report["checks"]))

    def test_no_interpreter_has_concrete_recovery(self):
        with patch.object(setup.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "3.12"):
                setup.locate()
        for platform, tip in (
            ("win32", "py install"),
            ("linux", "venv"),
            ("darwin", "brew install"),
        ):
            with patch.object(sys, "platform", platform):
                self.assertIn(tip, setup.python_help())

    def test_detect_another_python_after_unsupported_default(self):
        with patch.object(setup.shutil, "which", return_value=True), patch.object(
            setup, "run", side_effect=['["old",3,9]', '["path with spaces",3,12]']
        ):
            self.assertEqual(setup.locate(), Path("path with spaces"))


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "含 空格"
        self.args = SimpleNamespace(
            env_dir=self.folder,
            python=sys.executable,
            install=True,
            install_browser=False,
        )
        self.actions = []
        self.ok = dict(runtime_ready=True, repair=[])
        self.deps = dict(runtime_ready=False, repair=["requirements"])
        self.browser = dict(runtime_ready=False, repair=["chromium"])

    def start(self):
        return setup.prepare(self.args, self.actions)

    def test_default_is_read_only_when_packages_missing(self):
        self.args.install = False
        with patch.object(setup, "diagnose", return_value=self.deps):
            self.assertEqual(self.start(), self.deps)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.actions, [])

    def test_ready_python_does_not_even_create_env(self):
        with patch.object(setup, "diagnose", return_value=self.ok):
            self.assertTrue(self.start()["runtime_ready"])
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.actions, [])

    def test_unknown_directory_and_foreign_venv_survive(self):
        self.folder.mkdir()
        user = self.folder / "notes"
        user.write_text("keep")
        with self.assertRaisesRegex(RuntimeError, "--env-dir"):
            self.start()
        with patch.object(
            setup, "validate_env", return_value=sys.executable
        ), patch.object(setup, "diagnose", return_value=self.deps):
            with self.assertRaisesRegex(RuntimeError, "只读"):
                self.start()
        self.assertEqual(user.read_text(), "keep")
        self.assertEqual(self.actions, [])

    def test_install_once_then_reprobe_in_the_target(self):
        dest = setup.local_python(self.folder)
        with patch.object(setup, "validate_env", return_value=dest), patch.object(
            setup, "locate", return_value=sys.executable
        ), patch.object(setup, "run") as run, patch.object(
            setup, "diagnose", side_effect=[self.deps, self.ok, self.ok]
        ) as doctor:
            self.assertTrue(self.start()["runtime_ready"])
            self.assertTrue(self.start()["runtime_ready"])
            self.assertEqual(self.actions, ["create-venv", "install-requirements"])
            self.assertEqual(
                [c.args[0] for c in doctor.call_args_list], [sys.executable, dest, dest]
            )
            self.assertIn(ROOT / "requirements.txt", run.call_args.args[0])

    def test_browser_is_separately_authorized_and_bounded(self):
        with patch.object(setup, "locate", return_value=sys.executable), patch.object(
            setup, "run"
        ) as run, patch.object(setup, "diagnose", return_value=self.browser):
            self.assertFalse(self.start()["runtime_ready"])
            run.assert_not_called()
            self.args.install_browser = True
            self.assertFalse(self.start()["runtime_ready"])
            run.assert_called_once()
            self.assertEqual(self.actions, ["install-chromium"])

    def test_unrelated_error_cannot_trigger_an_install(self):
        self.args.install_browser = True
        with patch.object(setup, "locate", return_value=sys.executable), patch.object(
            setup, "run"
        ) as run, patch.object(
            setup, "diagnose", return_value=dict(runtime_ready=False, repair=[])
        ):
            self.assertFalse(self.start()["runtime_ready"])
            run.assert_not_called()

    def test_cli_invalid_explicit_path_cannot_fall_back(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/setup_env.py"),
                "--env-dir",
                str(self.folder),
                "--python",
                str(self.folder / "missing"),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("--python", json.loads(proc.stdout)["error"])
        self.assertFalse(self.folder.exists())
