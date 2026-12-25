import unittest

from analyze_reference_anchored import (
    decode_reference_review,
    geometry_reference_summary,
    protocol_audit,
    summarize_decoded,
)


class GeometryAndProtocolSummaryTests(unittest.TestCase):
    def test_geometry_summary_computes_reductions_from_rows(self):
        rows = [
            {"case": 1, "v5_rms_disp": 0.08, "v8_rms_disp": 0.06, "v8_rms_reduction_vs_v5": 0.25},
            {"case": 2, "v5_rms_disp": 0.10, "v8_rms_disp": 0.09, "v8_rms_reduction_vs_v5": 0.10},
        ]
        s = geometry_reference_summary(rows)
        assert s["cases"] == 2
        assert s["all_v8_lower_rms"] is True
        assert abs(s["min_rms_reduction_vs_v5"] - 0.10) < 1e-12
        assert abs(s["max_rms_reduction_vs_v5"] - 0.25) < 1e-12
        assert abs(s["mean_rms_reduction_vs_v5"] - 0.175) < 1e-12

    def test_protocol_audit_flags_unexpected_tool_use_count_without_claiming_targets_audited(self):
        a1 = protocol_audit({"tool_uses": 8}, expected_tool_uses=8)
        assert a1["tool_count_matches_expected"] is True
        assert a1["tool_targets_audited"] is False
        a2 = protocol_audit({"tool_uses": 12}, expected_tool_uses=8)
        assert a2["tool_count_matches_expected"] is False


class ReferenceAnchoredDecodeTests(unittest.TestCase):
    def setUp(self):
        self.mapping = [
            {"case": 1, "flex": 66.5, "twist": -33.5, "X": "v8", "Y": "v5", "original_local_collision_pairs_at_pose": 0},
            {"case": 2, "flex": 120, "twist": 45, "X": "v5", "Y": "v8", "original_local_collision_pairs_at_pose": 25},
        ]

    def test_decodes_each_case_by_its_own_mapping_and_tallies_identities(self):
        raw = {
            "cases": [
                {"case": 1, "choice": "X", "confidence": "high", "reason": "a", "x_vs_r": "x1", "y_vs_r": "y1"},
                {"case": 2, "choice": "X", "confidence": "low", "reason": "b", "x_vs_r": "x2", "y_vs_r": "y2"},
            ],
            "summary": "s",
        }
        decoded = decode_reference_review(raw, self.mapping)
        assert decoded[0]["choice_identity"] == "v8"
        assert decoded[1]["choice_identity"] == "v5"
        summary = summarize_decoded(decoded)
        assert summary["v8_closer"] == 1
        assert summary["v5_closer"] == 1
        assert summary["ties"] == 0
        assert summary["medium_high_confidence"]["v8_closer"] == 1
        assert summary["medium_high_confidence"]["v5_closer"] == 0
        assert summary["v8_pair_win_points"] == 1.0

    def test_rejects_letter_outside_xy_and_duplicate_cases(self):
        raw = {"cases": [{"case": 1, "choice": "B", "confidence": "low", "reason": ""}, {"case": 1, "choice": "tie", "confidence": "low", "reason": ""}], "summary": ""}
        with self.assertRaises(AssertionError):
            decode_reference_review(raw, self.mapping)


if __name__ == "__main__":
    unittest.main()
