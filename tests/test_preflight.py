"""The minimum environment should give useful diagnostics even before pip install."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_skill import ROOT
from metrics.preflight import probe


class Doctor(unittest.TestCase):
    def test_no_native_dependencies(self):
        proc = subprocess.run(
            [sys.executable, "-S", str(ROOT / "scripts/shot.py"), "doctor", "--json"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        report = json.loads(proc.stdout)
        self.assertFalse(report["runtime_ready"])
        self.assertIn("requirements.txt", str(report["checks"]))

    def test_cannot_write_task_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "not-a-directory"
            path.write_text("untouched")
            result = probe(work_dir=path)
            self.assertFalse(result["runtime_ready"])
            self.assertEqual(path.read_text(), "untouched")

    def test_codec_failure_cannot_pass_on_browser_availability(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "metrics.preflight.subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 1, stderr=b"libx264 unavailable"
            ),
        ):
            result = probe(work_dir=tmp)
            self.assertFalse(result["runtime_ready"])
            self.assertIn("libx264", str(result["checks"]))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_filtered_package_names_missing_assets(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "metrics.preflight.__file__",
            str(Path(tmp) / "scripts" / "metrics" / "preflight.py"),
        ), patch(
            "metrics.preflight.importlib.import_module",
            side_effect=ImportError("missing"),
        ):
            report = probe(work_dir=tmp)
        problem = next(r for r in report["checks"] if r["name"] == "安装目录")
        self.assertEqual(problem["status"], "error")
        self.assertIn("scripts/metrics/torso.py", problem["detail"])
        self.assertNotIn("assets/RallyDisplaySC-Bold.otf", problem["detail"])
        self.assertIn("assets/layout.json", problem["detail"])
