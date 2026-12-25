import hashlib
import json
from pathlib import Path

V8_DIR = Path("results_minimal_weight_v8_checkpointed")
PKG = V8_DIR / "review_package"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def compact_tally(t):
    return {
        "n": t["n"],
        "v8_closer": t["v8_closer"],
        "v5_closer": t["v5_closer"],
        "ties": t["ties"],
        "v8_pair_win_points": t["v8_pair_win_points"],
        "v5_pair_win_points": t["v5_pair_win_points"],
    }


def main():
    br = load(V8_DIR / "review_reference_anchored_vs_v5/blind_review_results.json")
    r1s = br["reviewers"][0]["summary"]
    r2s = br["reviewers"][1]["summary"]
    assert br["combined_summary"]["v8_closer"] == 4 and br["combined_summary"]["v5_closer"] == 0 and br["combined_summary"]["ties"] == 12
    assert br["opposing_identity_choices_count"] == 0
    for pa in br["protocol_audits"]:
        assert pa["tool_count_matches_expected"] is True and pa["tool_uses"] == 8 and pa["tool_targets_audited"] is False

    ref_review_block = {
        "review_type": br["review_type"],
        "report": "review_reference_anchored_vs_v5/REFERENCE_ANCHORED_BLIND_REPORT.md",
        "results_json": "review_reference_anchored_vs_v5/blind_review_results.json",
        "mapping_seed": br["protocol"]["mapping_seed"],
        "per_reviewer_all": {"reviewer_1": compact_tally(r1s), "reviewer_2": compact_tally(r2s)},
        "per_reviewer_medium_high": {
            "reviewer_1": compact_tally(r1s["medium_high_confidence"]),
            "reviewer_2": compact_tally(r2s["medium_high_confidence"]),
        },
        "combined_all": compact_tally(br["combined_summary"]),
        "combined_medium_high": compact_tally(br["combined_medium_high"]),
        "medium_high_note": "Reviewer 1 cast all 8 votes at low confidence (medium/high n=0, NOT 0 wins with 6 ties); all 4 combined medium/high votes came from Reviewer 2 (all medium confidence).",
        "original_zero_local_collision_subset_combined": compact_tally(br["combined_original_zero_local_collision_poses_subset"]),
        "original_collision_poses_subset_combined": compact_tally(br["combined_original_collision_poses_subset"]),
        "cross_reviewer_agreement_count_of_8": br["agreement_count"],
        "opposing_identity_choices_count": br["opposing_identity_choices_count"],
        "protocol_audits": br["protocol_audits"],
        "geometry_vs_reference": br["geometry_vs_reference"],
        "interpretation_zh": {
            "directional_fidelity_gain": "参考保真度方向上 V8 优于 V5：两人合计全部 4 张非平局票都投给 V8（评审 1 两张 low，评审 2 一张 medium、一张 low），V5 一票未得；两人从未对同一案投出 V8 vs V5 的对立选择。唯一进入 medium/high 档的非平局票（评审 2 在 Case 2 120,45 的 medium 票）也指向 V8，其理由与评审 1 在该案 low 票的理由相互印证（V5 内角多出更突兀的小尖角/碎面、折槽连续性较差，V8 更平顺连贯、更接近 R）。",
            "modest_magnitude_and_confidence": "优势幅度温和且整体置信度偏低：16 票中 12 票判平；medium/high 档合计仅 4 票（1 V8 / 0 V5 / 3 平），评审 1 未贡献任何 medium/high 票。几何上 V8 在 8 案相对 R 的 RMS 位移全部小于 V5（约 17% 量级降幅），视觉投票方向与之相符，但不是外观质变。",
            "shared_residual_deviation_from_R": "两名评审独立指出 V5 与 V8 相对 R 存在共同的系统性偏差（内角小凸唇/前缘微凹、折槽宽窄深浅与右图亮过渡带形态不同于 R），且共同偏差大于候选彼此差异。这解释了为何非锚定三方案评审难以区分回拉与 V5，也说明“更接近原版外观”和“修复后外观更好看”是两个不同问题。",
            "no_opposing_aesthetic_conflict_in_this_test": "与自由审美盲评中两人对“平滑 vs 锐折”完全对立不同，锚定到同一参考 R 后两人没有出现任何一案的方向对立；这说明先前分歧确实主要来自审美准则定义不同，而非纯随机噪声。",
        },
        "caveats": [
            "AI blind review on grey software-rasterized stills; NOT human or modeler acceptance.",
            "Reference R itself has local intersections in 7 of the 8 selected poses (only Case 1 66.5:-33.5 has 0); grey stills without red overlays do not show internal interpenetration.",
            "tool_uses equals expected 8 for both reviewers (one Read per image), but full tool-target transcripts were not audited, so mapping non-access is not independently proven.",
        ],
    }

    manifest = load(PKG / "package_build_manifest.json")
    cross = load(PKG / "pmx_cross_parser_check.json")
    rb = load(PKG / "rollback_check/rollback_byte_identity.json")
    bbuild = load(PKG / "blend_build_report.json")
    bver = load(PKG / "blend_rollback_verification.json")
    vman = load(PKG / "visual_review/visual_review_manifest.json")

    assert cross["passed"] and manifest["rollback_byte_identical_to_original"]
    assert bver["passed"] and bver["rollback_script_max_group_weight_error_vs_original_all_vertices"] == 0.0

    package_block = {
        "directory": str(PKG.resolve()),
        "readme": str((PKG / "MODELER_REVIEW_README.md").resolve()),
        "candidate_pmx": manifest["candidate_pmx"],
        "candidate_pmx_sha256": manifest["candidate_pmx_sha256"],
        "candidate_pmx_patch_bytes_changed": manifest["candidate_pmx_patch_bytes_changed"],
        "changed_vertices_vs_original_count": manifest["changed_vertices_vs_original_count"],
        "cross_parser_passed": cross["passed"],
        "pmx_rollback_byte_identical_to_original": rb["byte_identical_to_original"],
        "blend_path": bbuild["blend_path"],
        "blend_sha256": bbuild["blend_sha256"],
        "blend_armature_and_modifier_verified": True,
        "blend_rollback_max_weight_error_all_vertices": bver["rollback_script_max_group_weight_error_vs_original_all_vertices"],
        "blend_roundtrip_v8_max_vertex_delta": bver["reapply_v8_deformed_roundtrip_max_vertex_delta"],
        "blend_verified_in_fresh_process_opened_from_disk": True,
        "blender_version": bbuild["blender_version"],
        "visual_review_clean_images": 5,
        "visual_review_collision_images": 5,
        "visual_review_blind_image_sets_copied": list(vman["blind_review_image_copies"].keys()),
        "modeler_signoff_template": str((PKG / "modeler_review_signoff_template.csv").resolve()),
        "human_modeler_signoff_completed": False,
        "native_mmd_verified": False,
    }

    new_status = (
        "PASS_INDEPENDENT_NUMERIC_4532_AND_BLENDER_363_NO_WORSE_STATUS_VS_ORIGINAL; "
        "AI_REFERENCE_ANCHORED_FIDELITY_REVIEW_DIRECTIONALLY_FAVORS_V8_OVER_V5 (4:0 non-ties, 12 ties; medium/high n=4 with 1 V8 / 0 V5 / 3 ties); "
        "REVIEW_PACKAGE_BUILT_WITH_BYTE_IDENTICAL_PMX_ROLLBACK_AND_FRESH_PROCESS_BLEND_ROLLBACK_VERIFIED; "
        "human/modeler acceptance and native MMD still required"
    )

    vdir_summary_path = V8_DIR / "verification_summary.json"
    vs = load(vdir_summary_path)
    vs["status"] = new_status
    vs["reference_anchored_blind_review_vs_v5"] = ref_review_block
    vs["review_package"] = package_block
    vdir_summary_path.write_text(json.dumps(vs, ensure_ascii=False, indent=2), encoding="utf-8")

    lb_path = Path("experiment_leaderboard.json")
    lb = load(lb_path)
    idx = next(i for i, c in enumerate(lb["candidates"]) if c.get("label") == "minimal_weight_deviation_v8")
    lb["candidates"][idx]["status"] = new_status
    lb["candidates"][idx]["reference_anchored_blind_review_vs_v5"] = ref_review_block
    lb["candidates"][idx]["review_package"] = package_block
    lb_path.write_text(json.dumps(lb, ensure_ascii=False, indent=2), encoding="utf-8")

    sums = {}
    for p in sorted(PKG.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.json":
            sums[str(p.relative_to(PKG)).replace("\\", "/")] = hashlib.sha256(p.read_bytes()).hexdigest()
    (PKG / "SHA256SUMS.json").write_text(json.dumps(sums, ensure_ascii=False, indent=2), encoding="utf-8")

    # Re-read all three JSONs to prove parseability and persistence.
    assert load(vdir_summary_path)["status"] == new_status
    assert next(c for c in load(lb_path)["candidates"] if c.get("label") == "minimal_weight_deviation_v8")["status"] == new_status
    assert len(load(PKG / "SHA256SUMS.json")) == len(sums)
    print("Updated V8 verification_summary.json, leaderboard entry, and SHA256SUMS.json with", len(sums), "hashed package files.")


if __name__ == "__main__":
    main()
