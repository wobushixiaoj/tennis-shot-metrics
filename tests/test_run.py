import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from test_skill import sample, ROOT
from metrics.plan import read, write
from metrics.run import begin, verify_run, lineage
from shot import layout_reference


class EvidenceSource(unittest.TestCase):
    def test_independent_packet_rejects_legacy_swap_and_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            base = root / "old.json"
            write(base, sample())
            packet = root / "test"
            with self.assertRaises(ValueError):
                begin(sample(), packet, independent=True, reuse=base)
            begin(sample(), packet, independent=True)
            path = packet / "plan.json"
            p = read(path)
            self.assertIsNone(verify_run(p, path, True))
            with self.assertRaises(ValueError):
                verify_run(read(base), path)
            with self.assertRaises(ValueError):
                verify_run(read(base), base, True)
            with self.assertRaises(FileExistsError):
                begin(sample(), packet, independent=True)
            write(packet / "baseline.json", sample())
            with self.assertRaises(ValueError):
                verify_run(p, path)
            with patch("pathlib.Path.home", return_value=root):
                private = root / ".local/share/tennis-metrics/layout-reference.png"
                private.parent.mkdir(parents=True)
                private.write_bytes((ROOT / "assets/layout-reference.png").read_bytes())
                with patch.dict("os.environ", TENNIS_LAYOUT_REFERENCE=str(private)):
                    self.assertEqual(layout_reference(), private)
                    self.assertEqual(
                        layout_reference(True), ROOT / "assets/layout-reference.png"
                    )

    def test_coda_has_no_false_missing_cells(self):
        p = sample(2)
        p["shots"][1]["coda"] = True
        rows = lineage(p, None)["shots"]
        self.assertEqual(len(rows[0]["metrics"]), 5)
        self.assertFalse(rows[1]["metrics"])

    def test_daily_reuse_preserves_legacy_snapshot_and_writes_new_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "old.json"
            old = dict(sample(), schema="tennis-shot-metrics/1")
            write(base, old)
            folder = Path(tmp) / "new"
            begin(sample(), folder, reuse=base)
            self.assertEqual((folder / "baseline.json").read_bytes(), base.read_bytes())
            plan = read(folder / "plan.json")
            self.assertEqual(plan["schema"], "tennis-metrics/1")
            self.assertEqual(verify_run(plan, folder / "plan.json"), old)

    def test_daily_reuse_reports_identical_data_and_resets_copy(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "snap.json"
            packet = Path(d) / "run"
            write(base, sample())
            with self.assertRaisesRegex(ValueError, "原片"):
                begin(sample(2), packet, reuse=base)
            begin(sample(), packet, reuse=base)
            path = packet / "plan.json"
            plan = read(path)
            with self.assertRaisesRegex(ValueError, "独立"):
                verify_run(plan, path, True)
            prior = verify_run(plan, path)
            s = plan["shots"][0]
            self.assertEqual(s["note"]["lines"], [])
            s["recalculated"] = {"face": "重新标点复算"}
            result = lineage(plan, prior)["shots"][0]
            self.assertEqual(result["tracks"], "复用")
            self.assertEqual(result["metrics"]["face"], "复算")
            self.assertEqual(result["metrics"]["depth"], "复用")
            write(packet / "baseline.json", {})
            with self.assertRaisesRegex(ValueError, "快照"):
                verify_run(plan, path)
