"""Source-free fixtures for posture, typography and missing evidence."""

import math
import os
import unittest
from unittest.mock import patch

import numpy as np
from test_skill import sample
from metrics.plan import display, validate
from metrics.coverage import coverage, check_delivery
from metrics.torso import history, sweep, paint, audit_axes, paired_change
from metrics.render import check_glyphs, typography, font_path
from pose import candidates
from types import SimpleNamespace


def body():
    p = sample()
    p["run"] = {"mode": "independent"}
    s = p["shots"][0]
    s["turn_basis"] = "synthetic pose in camera coordinates"
    s["turn_xz"] = []
    for t in range(21, 35):
        q = [None] * 17
        q[5:7] = [[150, 80], [205, 80]]
        q[11:13] = [[160, 155], [200, 155]]
        s["pose"].append([t, q])
        a = math.radians((t - 21) * 6)
        s["turn_xz"].append(
            [t, [0, 0], [0.3 * math.cos(a), -0.3 * math.sin(a)], [0, 0], [0.26, 0]]
        )
    return p, s


class Torso(unittest.TestCase):
    def test_scored_shots_need_both_axes_in_both_windows(self):
        p, s = body()
        validate(p, p["source"])
        self.assertEqual(check_delivery(p, coverage(p))["level"], "paired")
        s["pose"] = []
        s.pop("turn_xz")
        with self.assertRaisesRegex(ValueError, "肩线.*髋线"):
            check_delivery(p, coverage(p))
        s["track_recheck"] = {
            k: dict(method="遮挡", frames=[21, 22]) for k in ("shoulders", "hips")
        }
        with self.assertRaisesRegex(ValueError, "需补证"):
            check_delivery(p, coverage(p))
        for proof in s["track_recheck"].values():
            proof["frames"] += [33, 34]
        self.assertEqual(check_delivery(p, coverage(p))["level"], "limited")

    def test_early_only_or_cropped_is_insufficient(self):
        p, s = body()
        s["pose"] = s["pose"][:7]
        self.assertTrue(
            all(
                row["visible"] == 0
                for row in audit_axes(p, s)
                if row["phase"] == "late"
            )
        )
        p["camera"] = [[0, 300, 0, 300]]
        self.assertFalse(any(row["visible"] for row in audit_axes(p, s)))

    def test_overlap_swap_drop_and_missing_depth_do_not_create_arcs(self):
        p, s = body()
        xyz = {f: v for f, *v in s["turn_xz"]}
        q = dict(s["pose"])

        def trail():
            return history(q, 30, 1, "shoulders", np.asarray, 30)

        seq = trail()
        turn = sweep(seq, xyz, 30, 1, "shoulders")
        self.assertAlmostEqual(turn["change_deg"], 30, places=1)
        self.assertIsNone(sweep(seq, {}, 30, 1, "shoulders"))
        self.assertIsNone(sweep(seq, xyz, 30, 1, "hips"))
        before = np.zeros((250, 400, 3), np.uint8)
        after = before.copy()
        paint(before, seq, "shoulders")
        paint(after, seq, "shoulders", estimate=turn)
        self.assertGreater(np.count_nonzero(before != after), 100)
        del xyz[29]
        self.assertIsNone(sweep(seq, xyz, 30, 1, "shoulders"))
        q[30][5:7] = q[30][5:7][::-1]
        self.assertEqual(len(trail()), 1)
        q[30][5] = q[30][6]
        self.assertEqual(trail(), [])
        q[30][5] = None
        self.assertEqual(trail(), [])
        with self.assertRaisesRegex(ValueError, "遮挡"):
            validate(p, p["source"])

    def test_motion_in_image_plane_does_not_manufacture_turns(self):
        p, s = body()
        for f, q in s["pose"]:
            q[5][0] += f
            q[6][0] += f
        s.pop("turn_xz")
        self.assertFalse(any(r["arc_frames"] for r in audit_axes(p, s)))
        s["pose"][7][1][5] = None
        self.assertEqual(
            len(history(dict(s["pose"]), 30, 1, "shoulders", np.asarray, 30)), 2
        )

    def test_comparison_refuses_different_times_or_one_frame(self):
        rows = []
        for key in ("shoulders", "hips"):
            rows.append(
                dict(
                    key=key,
                    phase="late",
                    longest=5,
                    arc_frames=4,
                    example={
                        "turn_estimate": dict(first=100, last=114, change_deg=-23)
                    },
                )
            )
        self.assertEqual(
            paired_change(rows, "late"),
            dict(first=100, last=114, shoulders=23, hips=23),
        )
        self.assertIsNone(paired_change(rows, "early"))
        rows[1]["example"]["turn_estimate"]["first"] = 101
        self.assertIsNone(paired_change(rows, "late"))
        rows[1]["arc_frames"] = 1
        self.assertNotIn("hips", paired_change(rows, "late"))

    def test_change_appears_after_impact_and_clears_before_next_swing(self):
        from metrics.render import Renderer
        from metrics.plan import contact
        from unittest.mock import patch

        p = sample(2)
        shots = p["shots"]
        for s in shots:
            t = contact(s)
            s["focus"] = dict(target="contact", window=[t - 1, t + 1])
        raw = np.zeros((360, 640, 3), np.uint8)
        findings = [
            dict(
                shot=1,
                face={},
                axes=[dict(key="shoulders", visible=4)],
                turn=dict(late=dict(first=28, last=32, shoulders=25)),
            )
        ]
        with patch("metrics.render.read_frame", return_value=raw), patch(
            "metrics.render.cv2.VideoCapture"
        ):
            r = Renderer("synthetic", p, findings)

        def header(f):
            return np.asarray(r.frame(raw, f))[45:98, 280:730]

        before = header(33)
        self.assertFalse(np.array_equal(header(34), before))
        self.assertTrue(np.array_equal(header(55), header(34)))
        self.assertTrue(np.array_equal(header(111), before))

    def test_candidate_identity_confidence_and_crop(self):
        p = SimpleNamespace(x=0.4, y=0.7, visibility=0.99, presence=0.9)
        points = [p] * 33
        points[12] = SimpleNamespace(x=0.1, y=0.2, visibility=0.1, presence=0.9)
        result = SimpleNamespace(pose_landmarks=[points])
        pose = candidates(result, [30, 40, 100, 200])
        self.assertEqual(pose[5], [70, 180])
        self.assertIsNone(pose[6])
        result.pose_landmarks.append(points)
        self.assertFalse(any(candidates(result, [30, 40, 100, 200])))

    def test_approved_font_geometry_and_small_positive_clearance(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(font_path().endswith("RallyDisplaySC-Bold.otf"))
            self.assertEqual(typography()["chinese"]["weight"], "Bold")
            check_glyphs("转肩与髋部 击球高 近直 约≈−15° 5–7 →")
            with self.assertRaisesRegex(ValueError, "缺字"):
                check_glyphs("🧬")
        self.assertEqual(display("clearance", 0.04), "<0.1")
        self.assertEqual(display("clearance", 0), "0.0")

    def test_turns_use_source_clock_even_when_output_drops_samples(self):
        from metrics.plan import LAYOUT

        p, s = body()
        p["source"]["fps"] = 59.94
        for f, a, b, c, d in s["turn_xz"]:
            angle = math.radians((f - 21) * 4)
            d[:] = [0.24 * math.cos(angle), -0.24 * math.sin(angle)]
        seen = set()
        for speed, fps in [(1.1, 30), (1.0, 30), (1.2, 24), (1.0, 60)]:
            with patch.dict(LAYOUT, speed=speed, fps=fps):
                rows = list(audit_axes(p, s))
                v = paired_change(rows, "late")
                self.assertEqual(set(v), {"first", "last", "shoulders", "hips"})
                self.assertLessEqual(v["last"], 34)
                self.assertGreaterEqual(v["first"], 21)
                seen.add(tuple(sorted(v.items())))
        self.assertEqual(len(seen), 1)
        # Cropping affects what is visible and must still trigger a visual check.
        p["camera"] = [[0, 300, 0, 300]]
        rows = list(audit_axes(p, s))
        self.assertFalse(any(r["visible"] for r in rows))
        self.assertEqual(paired_change(rows, "late"), v)
        s.pop("turn_xz")
        self.assertIsNone(paired_change(list(audit_axes(p, s)), "late"))
