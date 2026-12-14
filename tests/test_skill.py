"""Synthetic inputs exercise the package without personal footage, pose caches or model weights."""

import unittest, tempfile, sys, subprocess
from pathlib import Path
from unittest.mock import patch
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from metrics.plan import (
    EVENTS,
    LAYOUT,
    frame_state,
    validate,
    values,
    blank,
    read,
    write,
)
from metrics.render import Renderer
from metrics.face_dial import face_tip
from metrics.stroke_evidence_clock import observed_segments
from measure import Camera
from shot import layout_reference


def sample(n=1):
    src = {"width": 640, "height": 360, "fps": 30, "frames": 90 * n, "sha256": "c" * 64}
    plan = {
        "schema": "tennis-shot-metrics/1",
        "source": src,
        "title": "正手复盘",
        "camera": [[0, 0, 0, 640]],
        "shots": [],
    }
    for i in range(n):
        s = blank()
        off = i * 90
        for key, j in zip(EVENTS, (5, 21, 17, 34)):
            s["events"][key] = {
                "frame": off + j,
                "interval": [off + j - 1, off + j + 1],
                "basis": "synthetic test event",
            }
        s["observation"] = "synthetic"
        s["photo"] = {"frame": off + 34, "center": [260, 150], "width": 170}
        s["note"] = {
            "from": off + 56,
            "uses": ["clearance"],
            "lines": ["测试用例", "本列只在越网后填球高。"],
        }
        s["crossing"] = {
            "frame": off + 55,
            "ball": [491, 80],
            "tape": [491, 120],
            "basis": "synthetic",
        }
        s["landing"] = {
            "frame": off + 75,
            "from": off + 77,
            "ball": [547, 215],
            "court": [1.5, 9.2],
            "basis": "synthetic",
        }
        for name, v, j in zip(
            s["metrics"], (1.2, -7, 16, 1.2, [9, 10]), (34, 35, 42, 56, 77)
        ):
            s["metrics"][name] = {"from": off + j, "value": v, "basis": "synthetic"}
        s["tracks"]["arm"] = [
            [off + 32, 120, 110, 148, 154],
            [off + 33, 120, 110, 150, 158],
        ]
        s["tracks"]["ball"] = [[off + 34, 180, 156], [off + 35, 188, 153]]
        plan["shots"].append(s)
    return plan


class Review(unittest.TestCase):
    def test_reference_selection_offline(self):
        packaged = ROOT / "assets/layout-reference.png"
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            Path, "home", return_value=Path(tmp)
        ):
            self.assertEqual(layout_reference(), packaged)
            local = Path(tmp) / ".local/share/tennis-shot-metrics/layout-reference.png"
            local.parent.mkdir(parents=True)
            local.write_bytes(b"unreadable")
            self.assertEqual(layout_reference(), packaged)
            local.write_bytes(packaged.read_bytes())
            self.assertEqual(layout_reference(), local)
            with patch("shot.ROOT", Path(tmp) / "absent"):
                local.unlink()
                self.assertIsNone(layout_reference())

    def test_clock(self):
        p = sample()
        s = p["shots"][0]
        self.assertEqual(validate(p, p["source"]), 4)
        self.assertEqual(values(s, 33), ("",) * 5)
        self.assertEqual(values(s, 34), ("1.2", "", "", "", ""))
        self.assertEqual(values(s, 55), ("1.2", "−7", "16", "", ""))
        self.assertEqual(values(s, 56), ("1.2", "−7", "16", "1.2", ""))
        self.assertEqual(values(s, 77)[-1], "9–10")
        self.assertFalse(frame_state(p["shots"], 55)["copy"])
        self.assertEqual(frame_state(p["shots"], 76)["points"], ())
        self.assertEqual(frame_state(p["shots"], 77)["points"], (0,))

    def test_missing_keeps_column(self):
        p = sample(2)
        s = p["shots"][0]
        s["landing"] = None
        s["metrics"]["depth"] = {"missing": "遮挡"}
        self.assertEqual(validate(p, p["source"]), 8)
        at = frame_state(p["shots"], 170)
        self.assertEqual(at["points"], (1,))
        self.assertEqual([v[4] for v in at["values"]], ["", "9–10"])

    def test_more_than_page(self):
        n = LAYOUT["columns_per_page"]
        p = sample(n + 1)
        validate(p, p["source"])
        self.assertEqual(frame_state(p["shots"], n * 90 + 33)["page"], 0)
        state = frame_state(p["shots"], n * 90 + 34)
        self.assertEqual(
            (state["page"], len(state["values"]), len(state["points"])), (n, 1, n)
        )

    def test_no_invalid_evidence(self):
        for change in (
            lambda s: s["events"].pop("preparation"),
            lambda s: s["events"]["bounce"].update(frame=33),
            lambda s: s["metrics"]["depth"].update({"from": 46}),
            lambda s: s["note"].update({"from": 43}),
            lambda s: s["crossing"].pop("tape"),
            lambda s: s["photo"].update(frame=19),
            lambda s: s["metrics"]["face"].update(value=float("nan")),
            lambda s: s["landing"].update(court=[3, 5]),
        ):
            p = sample()
            change(p["shots"][0])
            with self.assertRaises(ValueError):
                validate(p, p["source"])
        p = sample()
        with self.assertRaises(ValueError):
            validate(p, dict(p["source"], sha256="changed"))

    def test_no_invented_segments(self):
        self.assertEqual(observed_segments({5: 1, 6: 2, 8: 3, 9: 4}, 8, 0, 9), [(5, 6)])

    def test_face(self):
        self.assertLess(face_tip(14, (0, 0), 10)[0], 0)
        self.assertGreater(face_tip(-8, (0, 0), 10)[0], 0)
        p = sample()
        s = p["shots"][0]
        s["metrics"]["face"]["value"] = "near"
        validate(p, p["source"])
        self.assertEqual(values(s, 84)[1], "近直")

    def test_world_planes(self):
        R = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
        K = np.array([[700, 0, 320], [0, 700, 180], [0, 0, 1]])
        t = -R @ np.array([1, -20, 2])
        cam = Camera({"K": K, "R": R, "t": t})

        def screen(v):
            uv = K @ (R @ v + t)
            return uv[:2] / uv[2]

        ans = cam.estimate(
            {
                "impact": screen([2, -10, 1.3]),
                "contact_depths_m": [-10],
                "crossing": [screen([2, 0, 3.14]), screen([2, 0, 0.94])],
                "bounce": screen([-1, 9, 0.0335]),
            }
        )
        self.assertAlmostEqual(ans["clearance_m"], 2.2)
        self.assertAlmostEqual(ans["height_m"][0], 1.3)
        np.testing.assert_allclose(ans["landing_xy_m"], [-1, 9])
        self.assertEqual(
            len(cam.hoop([320, 110, 321, 158, 310, 330, 290, 140], 1.28)), 2
        )

    def test_local_video(self):
        # A synthetic timing fixture, not evidence that any tennis stroke is correct.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "raw.avi"
            cmd = [sys.executable, str(ROOT / "scripts/shot.py")]
            out = cv2.VideoWriter(
                str(src), cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360)
            )
            self.assertTrue(out.isOpened())
            for f in range(90):
                out.write(np.full((360, 640, 3), f, np.uint8))
            out.release()
            subprocess.run(
                cmd + ["inspect", str(src), str(root / "packet")],
                cwd=root,
                check=True,
                stdout=subprocess.PIPE,
            )
            p = sample()
            p["source"] = read(root / "packet/plan.json")["source"]
            write(root / "p.json", p)
            r = Renderer(src, p)
            a = np.zeros((360, 640, 3), np.uint8)
            for f in [0, 32, 34, 35, 56, 57, 78]:
                self.assertEqual(r.frame(a, f).size, (1080, 1440))
            subprocess.run(
                cmd + ["render", str(src), str(root / "p.json"), str(root / "out")],
                cwd=root,
                check=True,
                stdout=subprocess.PIPE,
            )
            self.assertTrue((root / "out/index.html").exists())
            self.assertEqual(read(root / "out/audit.json")["frames"], 157)
            self.assertIn("9–10", (root / "out/shots.md").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
