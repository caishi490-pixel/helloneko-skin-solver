import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent


class QualityCliTests(unittest.TestCase):
    def test_cli_preserves_old_candidate_and_writes_full_quality_screening(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "quality"
            subprocess.run(
                [
                    sys.executable, str(ROOT / "run_quality_search.py"),
                    "--output", str(output),
                    "--initial", str(ROOT / "results" / "candidate.npz"),
                    "--iterations", "2",
                    "--seed", "11",
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["training_baseline_pairs"], sum(
                case["baseline_pairs"] for case in report["training_cases"]
            ))
            self.assertEqual(report["training_candidate_pairs"], 0)
            self.assertEqual(report["screening_cases"], 363)
            self.assertEqual(report["outside_region_changed_values"], 0)
            self.assertEqual(len(report["training_cases"]), 63)
            self.assertIn("training_structural_cases", report)
            self.assertIn([11, -45], report["training_poses"])
            self.assertIn([105, 0], report["training_poses"])
            self.assertTrue((output / "candidate.npz").is_file())
            with (output / "screening.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 363)
            self.assertIn("candidate_min_area", rows[0])
            self.assertIn("candidate_max_angle", rows[0])
            with np.load(output / "candidate.npz") as candidate:
                self.assertEqual(candidate["region"].shape, (24,))
                self.assertEqual(int(candidate["active"].sum()), 20)


if __name__ == "__main__":
    unittest.main()
