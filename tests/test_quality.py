"""Exercise failure modes with source-independent, synthetic shot records."""

import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from test_skill import sample
from metrics.coverage import check_delivery, coverage
from metrics.plan import validate, read
from shot import recover


def inspect_plan(plan):
    validate(plan, plan["source"])
    return check_delivery(plan, coverage(plan))


class EvidenceQuality(unittest.TestCase):
    def test_undeclared_absent_tracks_and_calibration(self):
        plan = sample(2)
        plan.pop("camera_calibration")
        for s in plan["shots"]:
            s["tracks"] = {}
            s.pop("pose", None)
        with self.assertRaisesRegex(ValueError, "相机标定.*持拍臂.*出球.*第2拍"):
            inspect_plan(plan)
        self.assertEqual(coverage(plan)["quality"]["level"], "pending")

    def test_one_value_in_thirty_is_never_a_complete_comparison(self):
        plan = sample(6)
        for i, s in enumerate(plan["shots"]):
            s["note"]["uses"] = []
            f = s["events"]["player_contact"]["frame"]
            for key in list(s["metrics"]):
                if i or key != "height":
                    s["metrics"][key] = dict(
                        missing="仅试验", recheck=dict(method="试验", frames=[f, f + 1])
                    )
        with self.assertRaisesRegex(ValueError, "第1拍的球深"):
            inspect_plan(plan)
        for s in plan["shots"]:
            f = s["events"]["player_contact"]["frame"]
            for m in s["metrics"].values():
                if "missing" in m:
                    m["recheck"]["frames"] = [
                        f - 1,
                        f,
                        f + 1,
                        f + 2,
                        f + 21,
                        f + 40,
                        f + 41,
                    ]
        result = inspect_plan(plan)
        self.assertEqual(result["level"], "diagnostic")
        self.assertEqual(result["unpaired"], list(range(1, 7)))

    def test_one_hidden_landing_is_reported_without_blocking_video(self):
        plan = sample(2)
        s = plan["shots"][0]
        s["landing"] = None
        s["metrics"]["depth"] = {
            "missing": "被截击",
            "recheck": {"frames": [56, 67, 70], "method": "过网后至对方截击，球未反弹"},
        }
        result = inspect_plan(plan)
        self.assertEqual(result["level"], "limited")
        self.assertEqual(result["missing_metrics"], [1])
        self.assertEqual(result["paired"], [1, 2])

    def test_track_recheck_must_cover_correct_layer_and_shot(self):
        plan = sample(2)
        s = plan["shots"][1]
        s["tracks"]["racket"][0][0] -= 1
        s["tracks"]["ball"] = [[146, 420, 74], [147, 427, 78]]
        s["track_recheck"] = {"racket": {"frames": [33, 34], "method": "上一拍"}}
        with self.assertRaisesRegex(ValueError, "第2拍 拍心.*第2拍 出球"):
            inspect_plan(plan)
        for key in ("ball", "racket"):
            s["track_recheck"][key] = {
                "frames": [124, 125],
                "method": "连续原帧局部遮挡",
            }
        self.assertEqual(inspect_plan(plan)["level"], "limited")

    def test_pose_can_support_visible_limbs_without_dedicated_model(self):
        p = sample()
        s = p["shots"][0]
        s["tracks"].pop("arm")
        joints = [None] * 17
        joints[8], joints[10] = [50, 60], [65, 77]
        s["pose"] = [[32, joints], [33, joints]]
        self.assertEqual(inspect_plan(p)["level"], "paired")
        joints[10] = None
        with self.assertRaisesRegex(ValueError, "持拍臂"):
            inspect_plan(p)

    def test_no_floor_mapping_for_air_and_no_singular_matrix(self):
        plan = sample()
        cal = plan["camera_calibration"]
        cal["K"][1] = cal["K"][0]
        with self.assertRaisesRegex(ValueError, "相机标定"):
            inspect_plan(plan)
        plan["camera_calibration"] = {
            "ground_homography": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        }
        with self.assertRaisesRegex(ValueError, "地面映射"):
            inspect_plan(plan)
        s = plan["shots"][0]
        s["note"]["uses"] = []
        for k in ("height", "face", "launch", "clearance"):
            s["metrics"][k] = {
                "missing": "无空间标定",
                "recheck": {
                    "method": "场地平面可见，缺少空间参照",
                    "frames": [34, 35, 36, 55, 56],
                },
            }
        self.assertEqual(inspect_plan(plan)["calibration"], "ground")

    def test_face_binding_required_for_delivery(self):
        p = sample()
        p["shots"][0]["metrics"]["face"].pop("sample_frame")
        with self.assertRaisesRegex(ValueError, "sample_frame"):
            inspect_plan(p)

    def test_no_remaining_shots_only_the_coda(self):
        p = sample(2)
        p["shots"][1].update(coda=True, coda_reason="二跳", tracks={})
        self.assertEqual(inspect_plan(p)["paired"], [1])

    def test_recovery_emits_source_windows_for_missing_tracks(self):
        plan = sample(2)
        s = plan["shots"][1]
        s["tracks"]["racket"] = []
        s["tracks"]["ball"] = []
        with tempfile.TemporaryDirectory() as tmp, patch("shot.sheet") as sheet:
            out = Path(tmp) / "recovery"
            recover(Path("synthetic"), plan, out)
            report = read(out / "coverage.json")
            self.assertEqual(sheet.call_count, 2)
            a, b = report["sheets"]
            self.assertEqual((a["key"], b["key"]), ("racket", "ball"))
            self.assertIn(124, a["frames"])
            self.assertEqual((min(b["frames"]), max(b["frames"])), (124, 145))
            self.assertEqual(report["quality"]["level"], "pending")

    def test_all_layers_unobservable_is_diagnostic_even_after_review(self):
        plan = sample()
        report = coverage(plan)
        s = plan["shots"][0]
        s["tracks"] = {}
        with self.assertRaisesRegex(ValueError, "无连续观测"):
            check_delivery(plan, report)
        s["track_recheck"] = {
            key: dict(frames=[34, 35], method="连续原帧不能分辨该部位")
            for key in ("arm", "leg", "racket", "ball")
        }
        self.assertEqual(inspect_plan(plan)["level"], "diagnostic")
