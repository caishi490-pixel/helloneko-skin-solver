import argparse
import json
from collections import Counter
from pathlib import Path

PAIR_KEYS = [
    ("original", "v5"),
    ("original", "pullback"),
    ("v5", "pullback"),
]
PAIR_NAMES = {pair: f"{pair[0]}_vs_{pair[1]}" for pair in PAIR_KEYS}


def decode_review(data, mapping):
    cases = []
    for case in data["cases"]:
        case_id = case["case"]
        row = mapping[case_id]
        slots = {key: row[key] for key in ("A", "B", "C")}
        assert sorted(slots.values()) == ["original", "pullback", "v5"]
        comparisons = []
        assert len(case["comparisons"]) == 3
        for comp in case["comparisons"]:
            pair = comp["pair"]
            assert pair in ("A-B", "A-C", "B-C")
            left_slot, right_slot = pair.split("-")
            left_id = slots[left_slot]
            right_id = slots[right_slot]
            choice = comp["choice"]
            if choice == "tie":
                winner = None
            elif choice == left_slot:
                winner = left_id
            elif choice == right_slot:
                winner = right_id
            else:
                raise AssertionError(choice)
            comparisons.append({
                "pair": pair,
                "left_slot": left_slot,
                "right_slot": right_slot,
                "left_identity": left_id,
                "right_identity": right_id,
                "choice_slot": choice,
                "choice_identity": winner,
                "confidence": comp["confidence"],
                "reason": comp["reason"],
            })
        flex = row["flex"]
        twist = row["twist"]
        cases.append({
            "case": case_id,
            "flex": flex,
            "twist": twist,
            "pose": f"{flex}:{twist}",
            "slots": slots,
            "comparisons": comparisons,
        })
    return cases


def summarize(decoded, confidence_filter=None):
    out = {}
    for left, right in PAIR_KEYS:
        key = PAIR_NAMES[(left, right)]
        record = {
            "left": left,
            "right": right,
            f"{left}_wins": 0,
            f"{right}_wins": 0,
            "ties": 0,
            "n": 0,
        }
        for case in decoded:
            for comp in case["comparisons"]:
                if {comp["left_identity"], comp["right_identity"]} != {left, right}:
                    continue
                if confidence_filter is not None and comp["confidence"] not in confidence_filter:
                    continue
                record["n"] += 1
                winner = comp["choice_identity"]
                if winner is None:
                    record["ties"] += 1
                elif winner == left:
                    record[f"{left}_wins"] += 1
                elif winner == right:
                    record[f"{right}_wins"] += 1
                else:
                    raise AssertionError(comp)
        assert record["n"] == record[f"{left}_wins"] + record[f"{right}_wins"] + record["ties"]
        out[key] = record
    return out


def pair_win_points(decoded):
    totals = Counter()
    details = []
    for case in decoded:
        scores = Counter()
        for comp in case["comparisons"]:
            left = comp["left_identity"]
            right = comp["right_identity"]
            winner = comp["choice_identity"]
            if winner is None:
                scores[left] += 0.5
                scores[right] += 0.5
            else:
                scores[winner] += 1
        details.append({"case": case["case"], "pair_win_points": dict(scores)})
        for key, value in scores.items():
            totals[key] += value
    return {"total_pair_win_points": dict(totals), "per_case": details}


def fmt_record(value):
    left, right = value["left"], value["right"]
    return f"{value[f'{left}_wins']} / {value[f'{right}_wins']} / {value['ties']} (n={value['n']})"


def write_markdown(result, path):
    lines = [
        "# 回拉 t=0.93 三方案匿名盲评报告（original / V5 / pullback）",
        "",
        "> 评审性质：AI 盲评，不是人工或建模师验收。图为灰模软件光栅化静帧，不带红标穿插提示；暗窄区域同时受几何与 shading 影响。",
        "",
        "## 结论",
        "",
        "1. **回拉 7% 不是相对 V5 的已证实视觉升级。** 两名评审各自对 V5 vs 回拉给出 5/6 平局，唯一非平局方向相反：评审 1 在 Case 2（120°, +45°）以 low confidence 选回拉，评审 2 在同一案以 medium confidence 选 V5。全部 12 组两人合计 1 胜对 1 胜、10 平；medium/high 置信度下只有评审 2 的 6 组进入统计（评审 1 的 6 组全是 low confidence，故 medium/high 子集为 n=0），结果为 V5 1 胜、回拉 0 胜、5 平。",
        "2. **V5 与回拉同属一个“修复外观簇”。** 两人都把主要区分放在原版与该修复簇之间，而不是 V5 与回拉之间。",
        "3. **评审分歧来自审美准则相反，不能靠平均票数消解。**",
        "   - 评审 1 偏好浅、顺、连续、内侧开口舒展的折面，把深窄暗 V 槽、小凸唇、尖收口视作退步：原版对 V5 6:0，原版对回拉 6:0。",
        "   - 评审 2 偏好保留连续窄 V 槽、小凸唇和尖收口，把过度平滑视作“折痕被桥接抹平、收口圆钝”：V5 对原版 5:1，回拉对原版 5:1。",
        "4. **原版的视觉偏好不等于可交付。** 原版在 Blender 363 个整数姿态上仍有 2405 对全网格相交和 144 个 collision 状态；回拉在这些测试中全网格相交为 0、五类局部数值退步为 0，且逐案 Blender status 不比原版差（残留 6 个原版已有的 area 条件，均有改善）。",
        "",
        "## 逐案映射（按 case 解码，绝不跨 case 按 A/B/C 合并）",
        "",
        "| Case | 屈曲° | 扭转° | A | B | C |",
        "|---|---:|---:|---|---|---|",
    ]
    for row in result["mapping"]:
        lines.append(f"| {row['case']} | {row['flex']} | {row['twist']} | {row['A']} | {row['B']} | {row['C']} |")

    lines += ["", "## 三对身份比分（左胜 / 右胜 / 平）", ""]
    for reviewer in result["reviewers"]:
        lines += [f"### {reviewer['reviewer_id']}", "", "| 身份对 | 全部 | medium/high 置信度 |", "|---|---|---|"]
        medium_high = result["confidence_stratified"]["medium_high"]["reviewer1" if reviewer["reviewer_id"] == "reviewer_1" else "reviewer2"]
        for key, value in reviewer["pairwise_summary"].items():
            lines.append(f"| {key} | {fmt_record(value)} | {fmt_record(medium_high[key])} |")
        points = reviewer["pair_win_points"]["total_pair_win_points"]
        lines += ["", f"Pair-win points（胜 1、平 0.5、负 0，每案满点 3）：{points}", ""]
        lines += [f"评审总结原文：{reviewer['raw']['summary']}", ""]

    lines += [
        "## 逐案逐项原始选择与解码理由",
        "",
    ]
    for reviewer in result["reviewers"]:
        lines += [f"### {reviewer['reviewer_id']} 明细", ""]
        for case in reviewer["decoded_cases"]:
            lines.append(f"- **Case {case['case']}（{case['flex']}° / 扭转 {case['twist']}°）**，槽位 A={case['slots']['A']}、B={case['slots']['B']}、C={case['slots']['C']}")
            for comp in case["comparisons"]:
                chosen = comp["choice_identity"] or "tie"
                lines.append(f"  - {comp['pair']}（{comp['left_identity']} vs {comp['right_identity']}）→ 槽位 {comp['choice_slot']} → **{chosen}** [{comp['confidence']}]：{comp['reason']}")
        lines.append("")

    lines += [
        "## 协议审计与局限",
        "",
        "- 两名评审均报告 `tool_uses=12`，与六张图各读两遍相符；未独立审计全部工具目标，因此记为“次数合理”，不伪称已证明从未读取映射。",
        "- 每位评审对 Case 独立判断，槽位平衡已核验：每个身份在 A、B、C 各出现两次。",
        "- 灰模静帧不显示内部穿插，不能替代 BVH/Blender 碰撞验证；AI 评审不能替代建模师验收。",
        "- 原生 MMD 未做（本机未发现 MikuMikuDance / PMX Editor / nanoem）。",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path("results_pullback_probe/review_blind_three_way"))
    args = parser.parse_args()
    root = args.directory
    owner = root / "organizer_only"
    mapping_data = json.loads((owner / "blind_mapping.json").read_text(encoding="utf-8"))
    mapping = {row["case"]: row for row in mapping_data["mapping"]}
    assert len(mapping) == 6

    specs = [
        ("reviewer_1", "a230e8c9fe66a6324", {"subagent_tokens": 224766, "tool_uses": 12, "duration_ms": 149657}, "reviewer1_raw.json"),
        ("reviewer_2", "a9fbeceba29226150", {"subagent_tokens": 325315, "tool_uses": 12, "duration_ms": 163502}, "reviewer2_raw.json"),
    ]
    reviewers = []
    for reviewer_id, task_id, metadata, filename in specs:
        raw = json.loads((owner / filename).read_text(encoding="utf-8"))
        decoded = decode_review(raw, mapping)
        reviewers.append({
            "reviewer_id": reviewer_id,
            "task_id": task_id,
            "metadata": metadata,
            "protocol_confidence": "medium_high_tool_count_plausible_targets_unaudited",
            "raw": raw,
            "decoded_cases": decoded,
            "pairwise_summary": summarize(decoded),
            "pair_win_points": pair_win_points(decoded),
        })

    s1 = reviewers[0]["pairwise_summary"]
    s2 = reviewers[1]["pairwise_summary"]
    combined = {}
    for key in s1:
        a, b = s1[key], s2[key]
        left, right = a["left"], a["right"]
        combined[key] = {
            "left": left,
            "right": right,
            f"{left}_wins": a[f"{left}_wins"] + b[f"{left}_wins"],
            f"{right}_wins": a[f"{right}_wins"] + b[f"{right}_wins"],
            "ties": a["ties"] + b["ties"],
            "n": a["n"] + b["n"],
        }

    strata = {}
    for label, confidence_filter in [
        ("high_only", {"high"}),
        ("medium_high", {"high", "medium"}),
        ("low_only", {"low"}),
    ]:
        strata[label] = {
            "reviewer1": summarize(reviewers[0]["decoded_cases"], confidence_filter),
            "reviewer2": summarize(reviewers[1]["decoded_cases"], confidence_filter),
        }

    agreement = []
    for case1, case2 in zip(reviewers[0]["decoded_cases"], reviewers[1]["decoded_cases"]):
        assert case1["case"] == case2["case"]
        by_pair2 = {item["pair"]: item for item in case2["comparisons"]}
        row = {"case": case1["case"], "pairs": []}
        for comp1 in case1["comparisons"]:
            comp2 = by_pair2[comp1["pair"]]
            row["pairs"].append({
                "pair": comp1["pair"],
                "identities": sorted([comp1["left_identity"], comp1["right_identity"]]),
                "r1_choice_identity": comp1["choice_identity"],
                "r2_choice_identity": comp2["choice_identity"],
                "same_choice_identity": comp1["choice_identity"] == comp2["choice_identity"],
            })
        agreement.append(row)

    result = {
        "review_type": "AI three-way anonymous round-robin blind review; NOT human or modeler acceptance",
        "protocol": {
            "images": "images/pair_01.png .. pair_06.png (A top, B middle, C bottom; two views per block, grey shading, no red collision overlay, no identity labels)",
            "mapping_file": "organizer_only/blind_mapping.json",
            "mapping_seed": mapping_data.get("seed"),
            "slot_balance": "Each identity occupies A, B, C exactly twice across six cases; decode per case, never pool letters across cases.",
            "comparison_structure": "18 comparisons per reviewer: 6 cases x (A-B, A-C, B-C), decoded into three identity pairs.",
            "protocol_caveats": [
                "Both reviewers reported tool_uses=12, consistent with two read passes over six images; full tool-target transcripts were not independently audited, so this is a plausibility check rather than proof of mapping non-access.",
                "Images are software-rasterized grey geometry with adjacent context faces, not final MMD/Blender material renders; dark narrow regions reflect shading and geometry together and do not by themselves prove or disprove interpenetration.",
                "Reviewers were not given collision counts or weight-deviation metrics.",
            ],
        },
        "mapping": mapping_data["mapping"],
        "reviewers": reviewers,
        "combined_pairwise_summary_arithmetic_only": combined,
        "confidence_stratified": strata,
        "cross_reviewer_choice_identity_agreement": agreement,
        "interpretation": {
            "headline": "The two AI reviewers apply opposing aesthetic criteria to inner-elbow creases, so their pooled vote is arithmetic bookkeeping, not a coherent quality ranking.",
            "reviewer1_criterion": "Prefers shallower, smoother, continuous creases with wider/softer inner opening and fewer dark narrow V grooves, lips, and sharp closures.",
            "reviewer2_criterion": "Prefers preserved narrow V-groove depth, small lip and sharp crease closure as natural wrinkle structure, and penalizes smooth bridging as over-flattened.",
            "collision_reminder": "Original has 2405 intersecting face pairs and 144 collision statuses across the 363 integer Blender poses; its visual preference in grey renders without intersection overlays does not make it collision-free.",
            "next_gate": "Human/modeler review must see both naturalness without red labels and collision evidence, and judge whether a natural inner elbow at each pose needs a crisp crease or a softer fold.",
        },
    }
    output = root / "blind_review_results.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(result, root / "THREE_WAY_BLIND_REVIEW_REPORT.md")

    for reviewer in reviewers:
        print(reviewer["reviewer_id"], "points", reviewer["pair_win_points"]["total_pair_win_points"])
        for key, value in reviewer["pairwise_summary"].items():
            left, right = value["left"], value["right"]
            print(" ", key, value[f"{left}_wins"], value[f"{right}_wins"], value["ties"], f"(n={value['n']})")
    print("medium_high only")
    for who in ("reviewer1", "reviewer2"):
        for key, value in strata["medium_high"][who].items():
            left, right = value["left"], value["right"]
            print(" ", who, key, value[f"{left}_wins"], value[f"{right}_wins"], value["ties"], f"(n={value['n']})")


if __name__ == "__main__":
    main()
