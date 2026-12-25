import os
import json
import unittest
from pathlib import Path
import numpy as np

from repair import deformation_metrics, load_danica, quality_regression, skin


CODEX_WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
CODEX_RESULTS = CODEX_WORK.parent / "deliver" / "Danica-results.json"
LOCAL_RESULTS = Path(__file__).resolve().parent / "results"


class DeformationMetricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_danica(CODEX_WORK)
        cls.samples = np.load(CODEX_WORK / "samples.npz")

    def assert_metrics_match(self, actual, expected, angle_delta=0.005):
        for key in (
            "min_area", "min_stretch", "max_stretch",
            "p95_strain", "max_angle_change", "marked",
        ):
            with self.subTest(metric=key):
                delta = angle_delta if key == "max_angle_change" else 2e-5
                self.assertAlmostEqual(actual[key], expected[key], delta=delta)

    def test_original_metrics_match_independent_blender_results(self):
        cases = json.loads(CODEX_RESULTS.read_text(encoding="utf-8"))["cases"]
        expected = {
            (case["flex"], case["twist"]): (index, case)
            for index, case in enumerate(cases)
            if case["variant"] == "A" and case["flex"] in (90, 120)
        }
        self.assertEqual(len(expected), 6)

        for (flex, twist), (index, case) in expected.items():
            with self.subTest(flex=flex, twist=twist):
                actual = deformation_metrics(self.data, self.samples["V"][index])
                self.assert_metrics_match(actual, case)

    def test_first_candidate_metrics_match_independent_blender_results(self):
        verification = json.loads(
            (LOCAL_RESULTS / "blender_verification.json").read_text(encoding="utf-8"),
        )
        with np.load(LOCAL_RESULTS / "candidate.npz") as candidate:
            weights = candidate["weights"].copy()
        for case in verification["cases"]:
            if case["flex"] not in (90, 120):
                continue
            with self.subTest(flex=case["flex"], twist=case["twist"]):
                actual = deformation_metrics(
                    self.data, skin(self.data, weights, case["flex"], case["twist"]),
                )
                self.assert_metrics_match(actual, case, angle_delta=0.005)

    def test_quality_regression_names_each_worsened_metric(self):
        reference = {
            "min_area": 0.077, "min_stretch": 0.08, "max_stretch": 2.3,
            "max_angle_change": 173.0, "marked": 42,
        }
        candidate = {
            "min_area": 0.049, "min_stretch": 0.05, "max_stretch": 2.4,
            "max_angle_change": 177.0, "marked": 43,
        }

        actual = quality_regression(reference, candidate)

        self.assertAlmostEqual(actual["area"], 0.028)
        self.assertAlmostEqual(actual["compression"], 0.03)
        self.assertAlmostEqual(actual["stretch"], 0.1)
        self.assertAlmostEqual(actual["angle"], 4.0)
        self.assertEqual(actual["marked"], 1)
        self.assertEqual(quality_regression(reference, reference), {
            "area": 0.0,
            "compression": 0.0,
            "stretch": 0.0,
            "angle": 0.0,
            "marked": 0,
        })


if __name__ == "__main__":
    unittest.main()
