import unittest
from test_skill import sample
from calibrate import solve
from metrics.editorial import review_prompts, face_review
from measure import Camera
import numpy as np
from unittest.mock import patch


class Evidence(unittest.TestCase):
    def test_reprojection_uses_independent_points(self):
        camera = sample()["camera_calibration"]
        K, R, t = map(np.array, (camera["K"], camera["R"], camera["t"]))

        def row(x, y, z=0):
            a = K @ (R @ [x, y, z] + t)
            return [a[0] / a[2], a[1] / a[2], x, y, z]

        rows = [row(x, y) for x in (-4, 4) for y in (-4, 4)]
        check = [row(0, 1)]
        self.assertLess(solve(dict(fit=rows, check=check))["check_px"][0], 0.01)
        with self.assertRaises(ValueError):
            solve(dict(fit=rows, check=rows[:1]))
        with self.assertRaises(ValueError):
            solve(dict(fit=rows, check=check, K=K))
        points = rows + [row(5, 0, 1), row(-5, 0, 1), row(0, 0, 0.9), row(-3, 2, 2)]
        check[0][1] += 6
        fitted = solve(dict(fit=points, check=check, K=K))
        self.assertAlmostEqual(fitted["check_px"][0], 6, places=2)
        self.assertTrue(np.allclose(fitted["camera_calibration"]["R"], R))

    def test_same_frame_disagreement(self):
        p = sample()
        s = p["shots"][0]
        face = s["metrics"]["face"]
        marks = [310, 100, 314, 150, 304, 320, 288, 110]
        face["window"] = [dict(frame=f, hoop=marks) for f in (33, 34, 35)]
        face["window"][1]["repeat_hoop"] = [306, *marks[1:]]
        for limits in ([-18, -12], [-9, 1], [5, 7], [-9, -6]):

            def measure(window):
                return [
                    dict(
                        frame=q["frame"],
                        limits=limits if q["hoop"][0] == 306 else [-8, -4],
                    )
                    for q in window
                ]

            with patch.object(Camera, "window", side_effect=measure):
                if limits == [-9, -6]:
                    self.assertEqual(
                        face_review(p, s)["repeat_check"]["consistent_range"], [-8, -6]
                    )
                else:
                    with self.assertRaisesRegex(ValueError, "同帧复标"):
                        face_review(p, s)

    def test_flags_are_review_aids(self):
        s = sample()["shots"][0]
        s["focus"] = dict(target="left_foot", window=[42, 58])
        s["note"]["lines"] = ["打点接近第二拍", "拍面微盖"]
        flags = review_prompts(s, dict(status="相邻帧开合不同", offset=0), 30)
        self.assertEqual(len(flags), 3)
