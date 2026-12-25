import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np


class CommandLineTests(unittest.TestCase):
    def test_cli_writes_replayable_candidate_and_all_screening_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            completed = subprocess.run(
                [
                    sys.executable, "run_search.py",
                    "--iterations", "0", "--output", str(output),
                ],
                capture_output=True, text=True, timeout=120,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            with np.load(output / "candidate.npz") as archive:
                candidate = {name: archive[name] for name in archive.files}
            with (output / "screening.csv").open(encoding="utf-8-sig") as stream:
                rows = list(csv.DictReader(stream))
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))

            self.assertEqual(len(rows), 363)
            self.assertEqual(report["evaluations"], 25)
            self.assertEqual(report["region_size"], 24)
            self.assertEqual(report["active_vertices"], 20)
            self.assertEqual(int(candidate["region"].size), 24)
            np.testing.assert_allclose(
                candidate["weights"].sum(axis=1), 1.0, atol=1e-12,
            )


if __name__ == "__main__":
    unittest.main()
