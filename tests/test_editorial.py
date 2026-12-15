"""Exercise real focus geometry, clocks, measurement guards and rendered pixels."""

import unittest
from unittest.mock import patch
from test_skill import sample
import numpy as np
from metrics.editorial import check_focus, face_review, focus_points, review
from metrics.render import Renderer, axis
from metrics.plan import validate, frame_state
from measure import Camera
from shot import note_text


def packet(n=1):
    p = sample(n)
    for j, s in enumerate(p["shots"]):
        base = 90 * j
        s["note"].update(
            lead_from=base + 28, lead_uses=[], lines=["前脚落地，后脚提跟", "球已过网"]
        )
        s["focus"] = dict(
            target="right_foot", window=[base + 26, base + 39], why="跟步时刻与触球分开"
        )
        s["pose"] = []
        for t in range(base + 26, base + 40):
            q = [None] * 17
            q[13:17] = [[120, 150], [380, 152], [119, 227], [385, 226]]
            s["pose"].append([t, q])
        s["metrics"]["face"]["value"] = "near"
    return p


class Editorial(unittest.TestCase):
    def test_headline_and_wrapped_sentence_are_readable_without_layout(self):
        self.assertEqual(
            note_text(["拍头向上走", "球离拍后，", "飞过网带。"]),
            "拍头向上走。球离拍后，飞过网带。",
        )
        self.assertEqual(note_text(["先落脚。", "随后前挥。"]), "先落脚。 随后前挥。")
        self.assertEqual(note_text(["触球"]), "触球")

    def test_old_result_and_new_lead_never_share_copy(self):
        p = packet(2)
        validate(p, p["source"])
        rows = review(p)
        self.assertEqual(len(rows), 2)
        shots = p["shots"]
        self.assertTrue(frame_state(shots, 112)["history"])
        early = frame_state(shots, 118)
        self.assertTrue(early["lead"])
        self.assertEqual(early["current"], 1)
        self.assertFalse(early["history"] or early["copy"])
        self.assertFalse(any(early["values"][1]))
        self.assertEqual(frame_state(shots, 124)["values"][1][0], "1.2")
        self.assertFalse(frame_state(shots, 145)["copy"])
        self.assertTrue(frame_state(shots, 146)["copy"])
        shots[1]["note"]["lead_uses"] = ["clearance"]
        with self.assertRaisesRegex(ValueError, "未到的读数"):
            review(p)

    def test_first_exposure_never_blends_two_captions(self):
        p = packet()
        raw = np.zeros((360, 640, 3), np.uint8)
        with patch("metrics.render.read_frame", return_value=raw), patch(
            "metrics.render.cv2.VideoCapture"
        ):
            r = Renderer("synthetic", p, review(p))
        before = np.asarray(r.frame(raw, 33))[694:758, 580:1028]
        now = np.asarray(r.frame(raw, 34))[694:758, 580:1028]
        after = np.asarray(r.frame(raw, 35))[694:758, 580:1028]
        self.assertTrue(np.array_equal(before, np.asarray(r.guide)[:64]))
        self.assertTrue(np.array_equal(now, np.asarray(r.plain[0])[:64]))
        self.assertTrue(np.array_equal(after, np.asarray(r.photos[0])[:64]))

    def test_correct_foot_only_at_actual_exposure(self):
        p = packet()
        s = p["shots"][0]
        s["pose"][6][1][16] = None
        s["leg_side"] = "left"
        self.assertNotIn(32, focus_points(s))
        self.assertEqual(focus_points(s)[31][-2:], [385, 226])
        with patch(
            "metrics.render.read_frame", return_value=np.zeros((360, 640, 3), np.uint8)
        ), patch("metrics.render.cv2.VideoCapture"):
            r = Renderer("synthetic", p, review(p))

        def marked(f):
            a = np.zeros((360, 640, 3), np.uint8)
            r.body(a, 0, f, np.asarray)
            return [int(a[219:233, x + 16 : x + 25].max()) for x in (119, 385)]

        self.assertEqual(marked(31)[0], 0)
        self.assertGreater(marked(31)[1], 150)
        self.assertEqual(marked(32), [0, 0])
        self.assertEqual(marked(40), [0, 0])
        del s["pose"]
        with self.assertRaisesRegex(ValueError, "right_foot"):
            check_focus(p, 0)

    def test_focus_requires_visible_overlap_not_just_supplied_rows(self):
        p = packet()
        s = p["shots"][0]
        s["note"].update(lead_from=39)
        with self.assertRaisesRegex(ValueError, "可见"):
            check_focus(p, 0)
        s["note"]["lead_from"] = 28
        p["camera"] = [[0, 0, 0, 250]]
        with self.assertRaisesRegex(ValueError, "可见"):
            check_focus(p, 0)
        p["camera"] = [[0, 0, 0, 640]]
        s["focus"]["target"] = "left_foot"
        check_focus(p, 0)
        s["focus"]["target"] = "face"
        with self.assertRaisesRegex(ValueError, "特写"):
            check_focus(p, 0)
        s["focus"]["target"] = "landing"
        with self.assertRaisesRegex(ValueError, "首跳"):
            check_focus(p, 0)

    def test_angle_requires_stable_sign_and_honest_exposure(self):
        p = sample()
        s = p["shots"][0]
        face = s["metrics"]["face"]
        with self.assertRaisesRegex(ValueError, "前、中、后"):
            face_review(p, s)
        face["window"] = [
            dict(frame=f, hoop=[310, 100, 314, 150, 304, 320, 288, 110])
            for f in (33, 34, 35)
        ]
        limits = [
            dict(frame=f, limits=v)
            for f, v in zip((33, 34, 35), ([5, 8], [-8, -5], [-9, -3]))
        ]
        with patch.object(Camera, "window", return_value=limits):
            self.assertEqual(face_review(p, s)["status"], "相邻帧开合不同")
            limits[1]["limits"] = [-8, 2]
            with self.assertRaisesRegex(ValueError, "跨零"):
                face_review(p, s)
            s["photo"]["frame"] = 35
            self.assertEqual(face_review(p, s)["offset"], 1)
            face["value"] = 7
            with self.assertRaisesRegex(ValueError, "方向"):
                face_review(p, s)

    def test_sparse_table_gives_current_column_more_room(self):
        p = packet(6)
        st = frame_state(p["shots"], 55)
        wide = np.asarray(axis(p["shots"], 0, 0, st["values"]))
        for s in p["shots"]:
            s.pop("focus")
        legacy = np.asarray(axis(p["shots"], 0, 0, st["values"]))
        self.assertEqual(wide.shape, legacy.shape)
        shade = [42, 70, 64]
        self.assertGreater(
            np.all(wide[40] == shade, axis=-1).sum(),
            np.all(legacy[40] == shade, axis=-1).sum(),
        )
