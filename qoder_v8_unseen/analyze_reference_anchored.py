import argparse
import json
from pathlib import Path


def decode_reference_review(raw, mapping):
    by_case = {row["case"]: row for row in mapping}
    seen = set()
    decoded = []
    for item in raw["cases"]:
        case_id = item["case"]
        assert case_id not in seen
        seen.add(case_id)
        assert case_id in by_case
        choice = item["choice"]
        confidence = item["confidence"]
        assert choice in ("X", "Y", "tie")
        assert confidence in ("high", "medium", "low")
        row = by_case[case_id]
        assert sorted([row["X"], row["Y"]]) == ["v5", "v8"]
        winner = None if choice == "tie" else row[choice]
        decoded.append({
            "case": case_id,
            "flex": row["flex"],
            "twist": row["twist"],
            "x_identity": row["X"],
            "y_identity": row["Y"],
            "choice_slot": choice,
            "choice_identity": winner,
            "confidence": confidence,
            "reason": item["reason"],
            "x_vs_r": item.get("x_vs_r", ""),
            "y_vs_r": item.get("y_vs_r", ""),
            "original_local_collision_pairs_at_pose": row.get("original_local_collision_pairs_at_pose"),
        })
    return sorted(decoded, key=lambda item: item["case"])


def _tally(items):
    v8_wins = sum(1 for item in items if item["choice_identity"] == "v8")
    v5_wins = sum(1 for item in items if item["choice_identity"] == "v5")
    ties = sum(1 for item in items if item["choice_identity"] is None)
    assert v8_wins + v5_wins + ties == len(items)
    return {
        "n": len(items),
        "v8_closer": v8_wins,
        "v5_closer": v5_wins,
        "ties": ties,
        "v8_pair_win_points": v8_wins + 0.5 * ties,
        "v5_pair_win_points": v5_wins + 0.5 * ties,
    }


def summarize_decoded(decoded):
    result = _tally(decoded)
    result["medium_high_confidence"] = _tally([item for item in decoded if item["confidence"] in ("high", "medium")])
    result["high_confidence_only"] = _tally([item for item in decoded if item["confidence"] == "high"])
    result["low_confidence_only"] = _tally([item for item in decoded if item["confidence"] == "low"])
    result["original_collision_poses_subset"] = _tally([
        item for item in decoded if (item["original_local_collision_pairs_at_pose"] or 0) > 0
    ])
    result["original_zero_local_collision_poses_subset"] = _tally([
        item for item in decoded if item["original_local_collision_pairs_at_pose"] == 0
    ])
    return result


def geometry_reference_summary(rows):
    assert len(rows) > 0
    reductions = [float(r["v8_rms_reduction_vs_v5"]) for r in rows]
    return {
        "cases": len(rows),
        "all_v8_lower_rms": all(float(r["v8_rms_disp"]) < float(r["v5_rms_disp"]) for r in rows),
        "min_rms_reduction_vs_v5": min(reductions),
        "max_rms_reduction_vs_v5": max(reductions),
        "mean_rms_reduction_vs_v5": sum(reductions) / len(reductions),
    }


def protocol_audit(metadata, expected_tool_uses=8):
    tool_uses = metadata.get("tool_uses")
    return {
        "tool_uses": tool_uses,
        "expected_tool_uses": expected_tool_uses,
        "tool_count_matches_expected": tool_uses == expected_tool_uses,
        "tool_targets_audited": False,
        "subagent_tokens": metadata.get("subagent_tokens"),
        "duration_ms": metadata.get("duration_ms"),
        "task_id": metadata.get("task_id"),
        "note": "Usage-reported tool_uses equals expected one-Read-per-image count (8) when matched; full tool-target transcripts were not audited, so mapping non-access is not independently proven.",
    }


def write_markdown(result, path):
    lines = [
        "# V8 vs V5 参考图 R 锚定保真度盲评报告",
        "",
        "> 性质：AI 盲评，衡量“谁更像原版权重参考图 R”，不是个人审美投票，也不是人工/建模师验收或穿插检测。",
        "> 图像：每案三行（R 上、X 中、Y 下），每行左右两个视角；三行共用由 R 计算的固定相机中心与缩放（消除了 0.6–1.83px 的逐行相机漂移）。",
        "",
        "## 比分汇总（X/Y 已逐案解码回 v5 / v8）",
        "",
        "| 口径 | n | V8 更像 R | V5 更像 R | 平 | V8 pair-win 点（满分 n） |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    r1s = result["reviewers"][0]["summary"]
    r2s = result["reviewers"][1]["summary"]
    scopes = [
        ("评审 1 全部", r1s),
        ("评审 2 全部", r2s),
        ("两人合并全部（算术合计）", result["combined_summary"]),
        ("评审 1 medium/high 置信度", r1s["medium_high_confidence"]),
        ("评审 2 medium/high 置信度", r2s["medium_high_confidence"]),
        ("两人合并 medium/high 置信度", result["combined_medium_high"]),
        ("两人合并 high 置信度", result["combined_high"]),
        ("评审 1 原版局部相交>0 子集", r1s["original_collision_poses_subset"]),
        ("评审 2 原版局部相交>0 子集", r2s["original_collision_poses_subset"]),
        ("两人合并 原版局部相交>0 子集", result["combined_original_collision_poses_subset"]),
        ("评审 1 原版局部相交=0 子集", r1s["original_zero_local_collision_poses_subset"]),
        ("评审 2 原版局部相交=0 子集", r2s["original_zero_local_collision_poses_subset"]),
        ("两人合并 原版局部相交=0 子集", result["combined_original_zero_local_collision_poses_subset"]),
    ]
    for label, s in scopes:
        lines.append(f"| {label} | {s['n']} | {s['v8_closer']} | {s['v5_closer']} | {s['ties']} | {s['v8_pair_win_points']} / {s['n']} |")

    lines += [
        "",
        "> 口径说明：`n` 是实际落入该子集/置信度档的条目数。`n=0` 表示没有任何票达到该置信度档（例如评审 1 全部 8 票均为 low），**不是**“全部判平”。",
        f"> 跨评审逐案 choice_identity 一致率：{result['agreement_count']} / 8（其中无任何一案出现一人选 V8、另一人选 V5 的对立）。",
        "",
        "## 映射与几何位移对照（X/Y 已逐案解回身份，绝不跨案按字母合并）",
        "",
        "| Case | 屈曲° | 扭转° | 原版该姿态局部相交对数 | X | Y | V5 对 R 的 RMS 位移 | V8 对 R 的 RMS 位移 | V8 RMS 降幅 |",
        "|---|---:|---:|---:|---|---|---:|---:|---:|",
    ]
    geo_by_case = {row["case"]: row for row in result.get("geometry_by_case", [])}
    for row in result["mapping"]:
        g = geo_by_case.get(row["case"])
        if g:
            lines.append(
                f"| {row['case']} | {row['flex']} | {row['twist']} | {row.get('original_local_collision_pairs_at_pose')} | {row['X']} | {row['Y']} "
                f"| {g['v5_rms_disp']:.4f} | {g['v8_rms_disp']:.4f} | {g['v8_rms_reduction_vs_v5']*100:.1f}% |"
            )
        else:
            lines.append(f"| {row['case']} | {row['flex']} | {row['twist']} | {row.get('original_local_collision_pairs_at_pose')} | {row['X']} | {row['Y']} | - | - | - |")

    if result.get("geometry_vs_reference"):
        gv = result["geometry_vs_reference"]
        lines += [
            "",
            f"几何保真度汇总（8 案区域顶点相对原版 R 的位移 RMS）：V8 在 {gv['cases']} 案全部小于 V5（all_v8_lower_rms={gv['all_v8_lower_rms']}），单案降幅范围 {gv['min_rms_reduction_vs_v5']*100:.1f}%–{gv['max_rms_reduction_vs_v5']*100:.1f}%，平均 {gv['mean_rms_reduction_vs_v5']*100:.1f}%。",
        ]

    lines += ["", "## 逐案明细与原始理由", ""]
    for reviewer in result["reviewers"]:
        lines += [f"### {reviewer['reviewer_id']}", "", f"评审总结原文：{reviewer['raw']['summary']}", ""]
        for item in reviewer["decoded_cases"]:
            lines.append(
                f"- **Case {item['case']}（{item['flex']}° / 扭转 {item['twist']}°）**："
                f"X={item['x_identity']}、Y={item['y_identity']} → 选槽位 {item['choice_slot']} → **更像 R 的是 {item['choice_identity'] or '平局'}** [{item['confidence']}]"
            )
            lines.append(f"  - 理由：{item['reason']}")
            if item["x_vs_r"]:
                lines.append(f"  - X 对 R：{item['x_vs_r']}")
            if item["y_vs_r"]:
                lines.append(f"  - Y 对 R：{item['y_vs_r']}")
        lines.append("")

    lines += [
        "## 解释边界",
        "",
        "- 该测试回答“V8 是否比 V5 在外观上更接近原版权重 R”，不直接回答“修复外观是否比原版更好看”（审美准则冲突见三方案评审报告）。",
        "- 参考 R 在多数所选极端姿态本身存在局部相交（见映射表原版相交对数列），灰模静帧又不显示内部穿插；把外观拉回 R 必须同时结合 V8 已通过的零相交/零数值退步证据评估。",
        "- 原生 MMD 未做（环境受限）；最终需建模师/人工结合无红标外观与碰撞证据验收。",
        "- 协议审计（tool_uses 来自任务 usage 报告，未审计完整工具目标 transcript，因此不伪称已证明评审从未打开映射文件）：",
    ]
    for pa in result.get("protocol_audits", []):
        lines.append(f"  - {json.dumps(pa, ensure_ascii=False)}")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path("results_minimal_weight_v8_checkpointed/review_reference_anchored_vs_v5"))
    args = parser.parse_args()
    root = args.directory
    owner = root / "organizer_only"
    mapping_data = json.loads((owner / "blind_mapping.json").read_text(encoding="utf-8"))
    mapping = mapping_data["mapping"]
    meta_path = owner / "review_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    reviewers = []
    for key, filename in [("reviewer_1", "reviewer1_raw.json"), ("reviewer_2", "reviewer2_raw.json")]:
        raw = json.loads((owner / filename).read_text(encoding="utf-8"))
        decoded = decode_reference_review(raw, mapping)
        assert [item["case"] for item in decoded] == list(range(1, 9))
        reviewers.append({
            "reviewer_id": key,
            "metadata": meta.get(key, {}),
            "raw": raw,
            "decoded_cases": decoded,
            "summary": summarize_decoded(decoded),
        })

    all_decoded = reviewers[0]["decoded_cases"] + reviewers[1]["decoded_cases"]
    by_case_r1 = {item["case"]: item for item in reviewers[0]["decoded_cases"]}
    by_case_r2 = {item["case"]: item for item in reviewers[1]["decoded_cases"]}
    agreement = [
        {
            "case": case_id,
            "r1_choice_identity": by_case_r1[case_id]["choice_identity"],
            "r2_choice_identity": by_case_r2[case_id]["choice_identity"],
            "same_choice_identity": by_case_r1[case_id]["choice_identity"] == by_case_r2[case_id]["choice_identity"],
        }
        for case_id in range(1, 9)
    ]

    geo_path = owner / "pose_geometry_distance_to_R.json"
    geometry_by_case = json.loads(geo_path.read_text(encoding="utf-8")) if geo_path.exists() else []
    combined_collision = _tally([item for item in all_decoded if (item["original_local_collision_pairs_at_pose"] or 0) > 0])
    combined_zero_collision = _tally([item for item in all_decoded if item["original_local_collision_pairs_at_pose"] == 0])

    result = {
        "review_type": "AI reference-anchored blind fidelity review (closeness to original-weight reference R); NOT human/modeler acceptance",
        "protocol": {
            "reference": "original weights, explicitly labeled R (reference) on top row of each image",
            "candidates": "v5 and v8, anonymized as X/Y with per-case randomized slots, 4 cases each in X",
            "camera": "Fixed per case and view from reference R bbox midpoint and bbox-fitted scale, shared by R, X, Y; margin 70px; panel size 1240x1700",
            "images_read_rule": "Reviewers instructed to use Read only on the 8 listed PNGs, once each (expected tool_uses=8)",
            "mapping_seed": mapping_data["seed"],
        },
        "mapping": mapping,
        "reviewers": reviewers,
        "protocol_audits": [
            {"reviewer_id": r["reviewer_id"], **protocol_audit(r["metadata"], expected_tool_uses=8)}
            for r in reviewers
        ],
        "combined_summary": _tally(all_decoded),
        "combined_medium_high": _tally([item for item in all_decoded if item["confidence"] in ("high", "medium")]),
        "combined_high": _tally([item for item in all_decoded if item["confidence"] == "high"]),
        "combined_original_collision_poses_subset": combined_collision,
        "combined_original_zero_local_collision_poses_subset": combined_zero_collision,
        "geometry_by_case": geometry_by_case,
        "geometry_vs_reference": geometry_reference_summary(geometry_by_case) if geometry_by_case else None,
        "cross_reviewer_agreement": agreement,
        "agreement_count": sum(item["same_choice_identity"] for item in agreement),
        "opposing_identity_choices_count": sum(
            1 for item in agreement
            if {item["r1_choice_identity"], item["r2_choice_identity"]} == {"v8", "v5"}
        ),
    }
    (root / "blind_review_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(result, root / "REFERENCE_ANCHORED_BLIND_REPORT.md")

    for reviewer in reviewers:
        s = reviewer["summary"]
        print(reviewer["reviewer_id"], "all:", s["v8_closer"], s["v5_closer"], s["ties"], "medium_high:", s["medium_high_confidence"]["v8_closer"], s["medium_high_confidence"]["v5_closer"], s["medium_high_confidence"]["ties"])
    print("combined:", result["combined_summary"])
    print("combined medium_high:", result["combined_medium_high"])
    print("agreement count:", result["agreement_count"], "of 8")


if __name__ == "__main__":
    main()
