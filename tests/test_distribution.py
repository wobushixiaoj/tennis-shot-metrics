"""No model, Internet, OS-specific font or user material is required."""

import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from test_skill import ROOT
from metrics import render
from metrics.preflight import probe


class Distribution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.pkg = self.folder / "skill"
        self.out = self.folder / "out"
        self.out.mkdir()
        self.bold = ROOT / "assets/RallyDisplaySC-Bold.otf"
        self.env = patch.dict(os.environ)
        self.env.start()
        self.addCleanup(self.env.stop)
        for key in (
            "TENNIS_FONT",
            "TENNIS_FONT_INDEX",
            "TENNIS_DIGITS",
            "TENNIS_LAYOUT_REFERENCE",
        ):
            os.environ.pop(key, None)

    def test_no_binary_dependencies_in_core_payload(self):
        # The same known face stands in for a system font on CI.
        for sub in ("assets", "references", "scripts"):
            shutil.copytree(
                ROOT / sub,
                self.pkg / sub,
                ignore=shutil.ignore_patterns("*.otf", "*.png", "__pycache__"),
            )
        for name in ("SKILL.md", "README.md", "requirements.txt"):
            shutil.copyfile(ROOT / name, self.pkg / name)
        original = set(self.pkg.rglob("*"))
        with patch(
            "metrics.preflight.__file__", str(self.pkg / "scripts/metrics/preflight.py")
        ), patch("shot.ROOT", self.pkg), patch.object(
            render, "ROOT", self.pkg
        ), patch.object(
            render, "system_fonts", return_value=[(self.bold, 0)]
        ), patch(
            "metrics.preflight.subprocess.run",
            side_effect=OSError("no encoder for fixture"),
        ):
            os.environ["TENNIS_LAYOUT_REFERENCE"] = str(
                ROOT / "assets/layout-reference.png"
            )
            report = probe(work_dir=self.out, independent=True)
            checks = {c["name"]: c for c in report["checks"]}
            self.assertEqual(checks["安装目录"]["status"], "ok")
            self.assertIn("系统替代", checks["中文字体"]["detail"])
            self.assertEqual(report["layout_reference"]["source"], "generated")
            pic = Path(checks["排版参考"]["detail"])
            self.assertTrue(pic.is_relative_to(self.out.resolve()))
            with Image.open(pic) as im:
                self.assertEqual(im.size, (1080, 1440))
                im.verify()
            self.assertEqual(set(self.pkg.rglob("*")), original)
            (self.pkg / "scripts/metrics/torso.py").unlink()
            report = probe(work_dir=self.out, independent=True)
            self.assertIn("scripts/metrics/torso.py", str(report["checks"]))
            self.assertFalse(report["runtime_ready"])
            self.assertNotEqual(str(pic), report["layout_reference"]["path"])

    def test_missing_or_corrupt_font_cannot_silently_print_boxes(self):
        bad = self.folder / "broken.otf"
        bad.write_bytes(b"not a font")
        with patch.object(render, "system_fonts", return_value=[(bad, 0)]):
            with self.assertRaisesRegex(ValueError, "TENNIS_FONT"):
                render.select_font(self.folder / "none", None, None)
        with patch.object(render, "system_fonts", return_value=[(self.bold, 0)]):
            self.assertEqual(render.select_font(bad, None, None)[2], "system")

    def test_missing_ideographs_disqualify_font(self):
        fixture = self.folder / "partial.otf"
        shutil.copyfile(self.bold, fixture)
        with patch.object(render, "system_fonts", return_value=[]), patch.object(
            render, "missing_glyphs", return_value=["髋"]
        ):
            with self.assertRaisesRegex(ValueError, "TENNIS_FONT"):
                render.select_font(fixture, None, None)
            with self.assertRaisesRegex(ValueError, "缺字 髋"):
                render.select_font(fixture, str(fixture), "0")

    def test_explicit_face_wins_and_invalid_overrides_are_actionable(self):
        self.assertEqual(render.typography()["source"], "bundled")
        os.environ["TENNIS_FONT"] = str(self.bold)
        os.environ["TENNIS_FONT_INDEX"] = "0"
        self.assertEqual(render.typography()["source"], "custom")
        for index in ("-1", "abc", "9999"):
            os.environ["TENNIS_FONT_INDEX"] = index
            with self.assertRaisesRegex(ValueError, "TENNIS_FONT_INDEX"):
                render.font(46)
        os.environ["TENNIS_FONT"] = str(self.folder / "no.otf")
        del os.environ["TENNIS_FONT_INDEX"]
        with self.assertRaisesRegex(ValueError, "TENNIS_FONT"):
            render.font(32)


class ShareProfiles(unittest.TestCase):
    def test_invocation_matches_install_directory_and_layout(self):
        import json
        from tools.share import SKILL_ID

        entry = (ROOT / "SKILL.md").read_text(encoding="utf8").split("---", 2)[1]
        name = next(
            line.removeprefix("name: ").strip()
            for line in entry.splitlines()
            if line.startswith("name: ")
        )
        self.assertEqual(name, SKILL_ID)
        self.assertLessEqual(len(name), 15)
        self.assertEqual(
            json.loads((ROOT / "assets/layout.json").read_text(encoding="utf8"))[
                "name"
            ],
            name,
        )
        interface = (ROOT / "agents/openai.yaml").read_text(encoding="utf8")
        self.assertIn("$" + name + " ", interface)
        self.assertIn("$" + name + " ", (ROOT / "README.md").read_text(encoding="utf8"))

    def test_redskill_retains_all_code_and_core_documents(self):
        from tools.share import FILES, OPTIONAL_ASSETS, payload

        self.assertEqual(len(FILES), 37)
        lean = FILES - OPTIONAL_ASSETS
        self.assertEqual(len(lean), 34)
        self.assertTrue(
            {
                "SKILL.md",
                "README.md",
                "requirements.txt",
                "assets/OFL.txt",
                "assets/layout.json",
            }
            <= lean
        )
        self.assertEqual(
            {f for f in lean if f.endswith(".py")},
            {str(f.relative_to(ROOT)) for f in (ROOT / "scripts").rglob("*.py")},
        )
        for name in sorted(lean):
            source = (ROOT / name).read_bytes()
            self.assertEqual(payload(name, source, False), source)
            content = payload(name, source, True)
            if name != "README.md":
                self.assertEqual(content, source)
            if name.endswith(".md"):
                for ref in OPTIONAL_ASSETS:
                    self.assertNotIn(ref, content.decode("utf8"))
        self.assertIn(
            "scripts/shot.py doctor",
            payload("README.md", (ROOT / "README.md").read_bytes(), True).decode(),
        )
