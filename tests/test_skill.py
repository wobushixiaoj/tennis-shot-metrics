"""Synthetic inputs exercise the package without personal footage, pose caches or model weights."""

import os, unittest, tempfile, sys, subprocess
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
    stroke_label,
    validate,
    values,
    blank,
    read,
    write,
)
from metrics.render import Renderer
from metrics.motion_ribbon import motion_ribbon
from metrics.face_dial import face_tip
from metrics.stroke_evidence_clock import observed_segments
from measure import Camera
from shot import layout_reference, write_table


def sample(n=1):
    src = {"width": 640, "height": 360, "fps": 30, "frames": 90 * n, "sha256": "c" * 64}
    plan = {
        "schema": "tennis-metrics/1",
        "source": src,
        "title": "回合复盘",
        "camera": [[0, 0, 0, 640]],
        "camera_calibration": {
            "K": [[700, 0, 320], [0, 700, 180], [0, 0, 1]],
            "R": [[1, 0, 0], [0, 0, -1], [0, 1, 0]],
            "t": [-1, 2, 20],
        },
        "shots": [],
    }
    for i in range(n):
        s = blank()
        s["stroke"].update(
            kind="forehand",
            hand="right",
            grip="one_handed",
            style="drive",
            basis="synthetic grip",
        )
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
        s["metrics"]["face"]["sample_frame"] = off + 34
        s["tracks"]["leg"] = [
            [off + 30, 135, 180, 155, 230],
            [off + 31, 134, 181, 154, 231],
        ]
        s["tracks"]["racket"] = [[off + 33, 160, 156], [off + 34, 171, 153]]
        s["tracks"]["arm"] = [
            [off + 32, 120, 110, 148, 154],
            [off + 33, 120, 110, 150, 158],
        ]
        s["tracks"]["ball"] = [[off + 34, 180, 156], [off + 35, 188, 153]]
        plan["shots"].append(s)
    return plan


class Review(unittest.TestCase):
    def test_rename_preserves_old_plans_and_rejects_unknown_versions(self):
        p = sample()
        self.assertEqual(validate(p, p["source"]), 4)
        p["schema"] = "tennis-shot-metrics/1"
        self.assertEqual(validate(p, p["source"]), 4)
        self.assertEqual(p["schema"], "tennis-shot-metrics/1")
        with self.assertRaisesRegex(ValueError, "素材或计划"):
            validate(p, dict(p["source"], sha256="0" * 64))
        for schema in ("tennis-shot-metrics/2", "tennis-metrics/2", None):
            p["schema"] = schema
            with self.assertRaisesRegex(ValueError, "素材或计划"):
                validate(p, p["source"])

    def test_mixed_groundstrokes(self):
        p = sample(4)
        shots = p["shots"]
        shots[1]["stroke"].update(kind="backhand", grip="two_handed")
        shots[1]["tracks"]["other_arm"] = [[121, 240, 100, 244, 132]]
        shots[2]["stroke"].update(kind="backhand", style="slice")
        shots[3]["stroke"].update(
            kind="groundstroke",
            hand="unknown",
            grip="unknown",
            style="unknown",
            basis="手柄受遮挡",
        )
        shots[3]["tracks"]["arm"] = []
        self.assertEqual(validate(p, p["source"]), 16)
        self.assertEqual(
            [stroke_label(s) for s in shots[:3]],
            ["右手·正手·抽击", "右手·双反·抽击", "右手·单反·切削"],
        )
        self.assertIn("正反手不清", stroke_label(shots[3]))
        self.assertEqual(len(frame_state(shots, 350)["values"][1]), 5)
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp) / "shots.md"
            write_table(p, table)
            report = table.read_text(encoding="utf8")
            for shot in shots:
                self.assertIn(stroke_label(shot), report)
        for s in shots:
            s["stroke"]["hand"] = "left"
        self.assertEqual(validate(p, p["source"]), 16)
        self.assertEqual(stroke_label(shots[1]), "左手·双反·抽击")
        self.assertEqual(values(shots[1], 166)[1], "−7")

    def test_mixed_scope_and_missing_evidence(self):
        for kind, message in (
            ("serve", "本人发球"),
            ("volley", "本人截击"),
            ("overhead", "高压球"),
        ):
            p = sample(2)
            s = p["shots"][1]
            s["stroke"]["kind"] = kind
            s["events"] = {}
            with self.assertRaisesRegex(ValueError, "第2拍 " + message):
                validate(p, p["source"])
        for s_kind in ("backhand", "groundstroke"):
            p = sample()
            s = p["shots"][0]
            s["stroke"]["kind"] = s_kind
            s["events"].pop("bounce")
            with self.assertRaisesRegex(ValueError, "未解决的事件 bounce"):
                validate(p, p["source"])

    def test_no_implicit_forehand(self):
        for field, val in (
            ("kind", None),
            ("basis", ""),
            ("hand", "screen_right"),
            ("grip", "invalid"),
            ("style", "invalid"),
        ):
            p = sample()
            p["shots"][0]["stroke"][field] = val
            with self.assertRaisesRegex(ValueError, "第1拍"):
                validate(p, p["source"])
        p = sample(2)
        p["shots"][1].pop("stroke")
        with self.assertRaisesRegex(ValueError, "第2拍 缺拍型"):
            validate(p, p["source"])
        p["shots"][0].pop("stroke")
        self.assertEqual(validate(p, p["source"]), 8)
        self.assertEqual(stroke_label(p["shots"][0]), "未记录")
        p = sample()
        p["shots"][0]["tracks"]["other_arm"] = [[30, 20, 30, 40, 50]]
        with self.assertRaisesRegex(ValueError, "仅用于双手击球"):
            validate(p, p["source"])

    def test_visible_arms_at_render(self):
        # Separate limbs spatially so a wrong arm creates a measurable pixel error.
        r = Renderer.__new__(Renderer)
        r.fps = 30
        r.shots = sample()["shots"]
        s = r.shots[0]
        r.tracks = [{}]
        joints = [None] * 17
        joints[5:11] = [[50, 20], [160, 20], [50, 60], [160, 60], [50, 100], [160, 100]]
        r.skeleton = [{32: joints}]
        r.bearings = [{}]

        def visible():
            a = np.zeros((120, 210, 3), np.uint8)
            r.body(a, 0, 32, np.asarray)
            return tuple(bool(a[70:94, x - 3 : x + 4].any()) for x in (50, 160))

        self.assertEqual(visible(), (False, True))
        s["stroke"].update(hand="left", kind="backhand", style="slice")
        self.assertEqual(visible(), (True, False))
        s["stroke"].update(hand="unknown")
        self.assertEqual(visible(), (False, False))
        s["stroke"].update(grip="two_handed", style="drive")
        self.assertEqual(visible(), (True, True))
        joints[9] = None
        self.assertEqual(visible(), (False, True))
        r.skeleton = [{}]
        r.tracks = [{"other_arm": {32: np.array([50, 60, 50, 100])}}]
        self.assertEqual(visible(), (True, False))
        r.tracks = [{}]
        r.skeleton = [{32: joints}]
        r.bearings = [{}]
        del s["stroke"]
        self.assertEqual(visible(), (False, True))

    def test_wrist_markers_do_not_stack_on_one_grip(self):
        r = Renderer.__new__(Renderer)
        r.fps = 30
        r.shots = sample()["shots"]
        r.shots[0]["stroke"].update(kind="backhand", grip="two_handed")
        r.skeleton = [{}]
        for x, expected in ((60, [True, False]), (104, [True, True])):
            r.tracks = [
                {
                    "arm": {32: np.array([40, 40, 50, 80])},
                    "other_arm": {32: np.array([98, 40, x, 80])},
                }
            ]
            with patch("metrics.render.motion_ribbon", wraps=motion_ribbon) as draw:
                r.body(np.zeros((120, 140, 3), np.uint8), 0, 32, np.asarray)
                self.assertEqual(
                    [c.kwargs["bracket"] for c in draw.call_args_list], expected
                )

    def test_reference_selection_offline(self):
        packaged = ROOT / "assets/layout-reference.png"
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            Path, "home", return_value=Path(tmp)
        ):
            self.assertEqual(layout_reference(), packaged)
            local = Path(tmp) / ".local/share/tennis-metrics/layout-reference.png"
            local.parent.mkdir(parents=True)
            local.write_bytes(b"unreadable")
            self.assertEqual(layout_reference(), packaged)
            local.write_bytes(packaged.read_bytes())
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(layout_reference(), packaged)
            with patch.dict(os.environ, TENNIS_LAYOUT_REFERENCE=str(local)):
                self.assertEqual(layout_reference(), local)
                self.assertEqual(layout_reference(independent=True), packaged)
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
            packet = read(root / "packet/plan.json")
            self.assertEqual(packet["title"], "回合复盘")
            self.assertIsNone(packet["shots"][0]["stroke"]["kind"])
            p = sample()
            p["source"] = packet["source"]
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
