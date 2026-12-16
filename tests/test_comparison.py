import unittest, sys
from test_skill import sample, ROOT

sys.path.insert(0, str(ROOT))
from evals.compare import compare


class PairedChecks(unittest.TestCase):
    def test_different_images_or_missing_shots_are_explicit(self):
        a, b = sample(3), sample(3)
        b["shots"].pop(1)
        b["shots"][1]["photo"]["frame"] += 1
        out = compare(a, b)
        self.assertEqual(out["unmatched"], [["A", 2]])
        self.assertEqual(out["matched"][0]["same_exposure_face_delta_deg"], 0)
        self.assertNotIn("same_exposure_face_delta_deg", out["matched"][1])
        b["source"]["sha256"] = "f" * 64
        with self.assertRaises(ValueError):
            compare(a, b)
