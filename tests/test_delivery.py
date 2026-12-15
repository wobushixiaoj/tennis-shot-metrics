"""Exercise the default contract using only generated fixtures."""

import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from test_skill import sample
from shot import write_table, run, audio_filter
from metrics.plan import LAYOUT, frame_state, validate, write, read, digest
from metrics.coverage import coverage, check_delivery, windows
from metrics.playback import verify
from measure import Camera


class Delivery(unittest.TestCase):
    def test_audio_is_unshifted_unless_supported_by_current_source(self):
        p = sample()
        self.assertEqual(
            audio_filter(p, 3), f"atempo={LAYOUT['speed']},atrim=duration=3,apad"
        )
        p["audio_alignment"] = {"lag_seconds": 0.11}
        with self.assertRaisesRegex(ValueError, "音画校正"):
            validate(p, p["source"])
        p["audio_alignment"]["basis"] = "synthetic"
        validate(p, p["source"])
        self.assertIn("atrim=start=", audio_filter(p, 3))
        p["audio_alignment"]["lag_seconds"] = -0.11
        self.assertIn("adelay=100:all=1", audio_filter(p, 3))

    def test_unreviewed_face_requires_recovery(self):
        p = sample(2)
        a, b = p["shots"]
        a["metrics"]["face"] = {"missing": "框沿遮挡"}
        b["metrics"]["face"]["value"] = "near"
        report = coverage(p)
        self.assertEqual(
            report["counts"],
            {"estimate": 6, "interval": 2, "missing": 1, "qualitative": 1},
        )
        self.assertEqual(
            [(i, k) for i, k, *_ in windows(p)], [(1, "face"), (2, "face")]
        )
        with self.assertRaisesRegex(ValueError, "第1拍的拍面、.*第2拍"):
            check_delivery(p, report)
        a["metrics"]["face"]["recheck"] = {
            "frames": [33, 34, 35],
            "method": "局部连续原帧",
        }
        b["metrics"]["face"]["recheck"] = {"frames": [34], "method": "错拍"}
        with self.assertRaisesRegex(ValueError, "第2拍"):
            check_delivery(p, coverage(p))
        b["metrics"]["face"]["recheck"]["frames"] = [123, 124, 125]
        check_delivery(p, coverage(p))
        self.assertEqual(frame_state(p["shots"], 34)["values"][0][1], "")
        self.assertEqual(frame_state(p["shots"], 35)["values"][0][1], "未测")
        self.assertEqual(frame_state(p["shots"], 126)["values"][1][1], "近直")
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "shots.md"
            write_table(p, md)
            with md.with_suffix(".csv").open(encoding="utf-8-sig") as stream:
                rows = list(csv.reader(stream))
            self.assertEqual(rows[1][3], "未测")
            self.assertEqual(rows[2][3], "近直")
            self.assertIn("框沿遮挡", rows[1][-1])

    def test_ending_keeps_photo_without_an_empty_page(self):
        p = sample(LAYOUT["columns_per_page"] + 1)
        last = p["shots"][-1]
        last.update(coda=True, coda_reason="二跳")
        last["note"]["uses"] = []
        last["landing"] = None
        last["metrics"] = {k: {"missing": "二跳"} for k in last["metrics"]}
        validate(p, p["source"])
        report = coverage(p)
        self.assertEqual(report["scored"], len(p["shots"]) - 1)
        self.assertEqual(report["cells"], 5 * report["scored"])
        self.assertFalse(report["gaps"])
        final = frame_state(p["shots"], p["source"]["frames"] - 1)
        self.assertEqual(final["page"], 0)
        self.assertEqual(len(final["values"]), LAYOUT["columns_per_page"])
        self.assertEqual(final["current"], len(p["shots"]) - 1)

    def test_measure_separate_exposures(self):
        c = Camera(
            dict(K=[[750, 0, 320], [0, 750, 180], [0, 0, 1]], R=np.eye(3), t=[0, 0, 0])
        )
        obs = {
            "face_window": [
                dict(frame=f, hoop=[310, 100, 314, y, 304, 320, 288, 110])
                for f, y in [(17, 150), (18, 103), (19, 149)]
            ]
        }
        r = c.estimate(obs)["face_window"]
        self.assertEqual([s["frame"] for s in r], [17, 18, 19])
        self.assertEqual(len(r[0]["candidates"]), 3)
        self.assertIn("unresolved", r[1])
        self.assertLess(r[2]["limits"][0], r[2]["limits"][1])
        p = sample()
        shot = p["shots"][0]
        shot["metrics"]["face"]["sample_frame"] = 35
        with self.assertRaisesRegex(ValueError, "绑定同一张"):
            validate(p, p["source"])
        shot["photo"]["frame"] = 35
        validate(p, p["source"])

    def test_targeted_flight_windows_and_all_missing(self):
        p = sample()
        shot = p["shots"][0]
        shot.update(crossing=None, landing=None)
        shot["note"]["uses"] = []
        for k in shot["metrics"]:
            shot["metrics"][k] = {
                "missing": "缺少标定",
                "recheck": {"method": "查过原帧", "frames": [34, 36, 56, 75]},
            }
        validate(p, p["source"])
        for _, k, frames, crop in windows(p):
            self.assertTrue(frames and max(frames) < 90)
            if k in ("launch", "clearance", "depth"):
                self.assertGreaterEqual(min(frames), 34)
            self.assertEqual(crop is not None, k == "face")
        with self.assertRaisesRegex(ValueError, "全片无可量化"):
            check_delivery(p, coverage(p))

    def test_verify_compares_canonical_player_and_mp4_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "skill").mkdir()
            result = root / "中文 result"
            result.mkdir()
            video = result / "review.mp4"
            video.write_bytes(b"media")
            (result / "index.html").write_text("player")
            write(result / "audit.json", {"sha256": digest(video)})
            with patch("playwright.sync_api.sync_playwright"), patch(
                "metrics.playback.launch"
            ), patch(
                "metrics.playback.exercise", return_value=dict(frames=10, dropped=0)
            ) as check:
                verify(root / "skill" / ".." / "中文 result")
            self.assertEqual(check.call_args.args[1], result.resolve())
            self.assertEqual(read(result / "audit.json")["playback"], "passed")

    def test_retry_does_not_replace_export_or_keep_stale_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "review.mp4"
            video.write_bytes(b"identity change")
            write(
                root / "audit.json",
                {"sha256": "old", "player": {"browser": "old"}, "playback": "passed"},
            )
            with self.assertRaisesRegex(ValueError, "身份已改变"):
                verify(root)
            self.assertEqual(video.read_bytes(), b"identity change")
            state = read(root / "audit.json")
            self.assertEqual(state["playback"], "pending")
            self.assertNotIn("player", state)
            self.assertEqual(len(state["playback_errors"]), 1)

    def test_deliver_runs_player_after_export(self):
        import cv2
        from shot import identify

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "raw.avi"
            enc = cv2.VideoWriter(
                str(src), cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360)
            )
            for f in range(90):
                enc.write(np.full((360, 640, 3), f, np.uint8))
            enc.release()
            p = sample()
            p["source"] = identify(src)
            write(root / "plan.json", p)
            out = root / "final"
            with patch(
                "sys.argv",
                ["shot.py", "deliver", str(src), str(root / "plan.json"), str(out)],
            ), patch("shot.verify") as verify_export:
                run()
                verify_export.assert_called_once_with(out)
            for file in (
                "review.mp4",
                "index.html",
                "shots.csv",
                "shots.md",
                "coverage.json",
                "audit.json",
                "f000077.png",
            ):
                self.assertTrue((out / file).is_file(), file)
            state = read(out / "audit.json")
            self.assertEqual(state["sha256"], digest(out / "review.mp4"))
            self.assertEqual(state["playback"], "pending")
