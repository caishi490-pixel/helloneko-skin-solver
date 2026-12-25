import os
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from repair import (
    bone_weight,
    candidate_weights,
    editable_region,
    load_danica,
)


CODEX_WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
BLENDER = Path(os.environ.get("BLENDER_EXE", "blender"))


class BlenderVerificationTests(unittest.TestCase):
    def test_verifier_reproduces_original_four_collision_pairs_at_73_degrees(self):
        data = load_danica(CODEX_WORK)
        seeds = np.array([
            13764, 13744, 13719, 13793, 13765,
            13763, 13794, 13791, 13766, 13755,
        ])
        region = editable_region(data.F, data.patch, seeds)
        pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
        fractions = np.divide(
            bone_weight(data, 133)[region], pair,
            out=np.zeros_like(pair), where=pair > 1e-10,
        )
        weights = candidate_weights(data, region, fractions)

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            candidate = output / "candidate.npz"
            report = output / "verification.json"
            np.savez_compressed(
                candidate, weights=weights, region=region, fractions=fractions,
                source_sha256=np.array(data.sha256),
            )
            completed = subprocess.run(
                [
                    str(BLENDER), "-b", "--factory-startup", "--disable-autoexec",
                    "--python", "blender_verify.py", "--",
                    "--candidate", str(candidate), "--output", str(report),
                    "--poses", "73:0",
                ],
                capture_output=True, text=True, timeout=120,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(len(result["cases"]), 1)
            case = result["cases"][0]
            self.assertEqual(case["full_pairs"], 4)
            self.assertEqual(case["local_pairs"], 4)
            self.assertLess(case["numeric_max_error"], 1e-5)
            self.assertTrue(result["source_hash_unchanged"])


if __name__ == "__main__":
    unittest.main()
