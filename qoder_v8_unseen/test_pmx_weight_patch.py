import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from pmx_weight_patch import patch_pmx_weights, read_source_module
from repair import load_danica


WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
CANDIDATE = Path(__file__).resolve().parent / "results_quality_zero_training" / "candidate.npz"


class PmxWeightPatchTests(unittest.TestCase):
    def test_patch_is_byte_minimal_reloadable_and_source_unchanged(self):
        source = read_source_module(WORK)
        data = load_danica(WORK)
        original_bytes = source.SRC.read_bytes()
        with np.load(CANDIDATE) as candidate:
            weights = candidate["weights"].copy()

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "candidate.pmx"
            result = patch_pmx_weights(source.SRC, output, weights, data.sha256)
            output_bytes = output.read_bytes()
            original = source.Reader(source.SRC).read()
            restored = source.Reader(output).read()

        self.assertEqual(original_bytes, source.SRC.read_bytes())
        self.assertEqual(len(output_bytes), len(original_bytes))
        self.assertEqual(result.source_sha256, data.sha256)
        self.assertEqual(result.output_sha256, __import__("hashlib").sha256(output_bytes).hexdigest())
        self.assertTrue(np.array_equal(restored.I, original.I))
        self.assertTrue(np.allclose(restored.W, weights, atol=2e-6, rtol=0))
        self.assertGreater(result.bytes_changed, 0)

        allowed_offsets = set()
        for start, size in result.mutable_ranges:
            allowed_offsets.update(range(start, start + size))
        changed_offsets = {
            index for index, (before, after) in enumerate(zip(original_bytes, output_bytes)) if before != after
        }
        self.assertTrue(changed_offsets <= allowed_offsets)

    def test_refuses_to_overwrite_its_input_path(self):
        source = read_source_module(WORK)
        original_bytes = source.SRC.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary) / "model.pmx"
            model.write_bytes(original_bytes)
            with self.assertRaises(ValueError):
                patch_pmx_weights(model, model, np.zeros((1, 4)), None)
            self.assertEqual(model.read_bytes(), original_bytes)

    def test_wrong_source_hash_writes_nothing(self):
        source = read_source_module(WORK)
        data = load_danica(WORK)
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "should_not_exist.pmx"
            with self.assertRaises(ValueError):
                patch_pmx_weights(source.SRC, output, data.W, "0" * 64)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
