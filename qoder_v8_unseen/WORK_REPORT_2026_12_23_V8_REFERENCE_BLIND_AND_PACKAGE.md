# 达妮卡左肘局部权重修复：V8 参考锚定盲评与建模师评审包工作报告

- 报告日期：2026-12-23
- 执行者：Qoder（在本目录独立工作，不改动纯悦/Codex、软行、唯俏等其他 agent 的文件）
- 工作目录：`<qoder_work>/danica_local_repair`
- 用户授权来源：「你就继续推继续试错吧」及后续「继续」。本报告覆盖该授权下的本轮收尾工作：三方案盲评口径更正、V8 与 V5 的参考图 R 锚定盲评解码与报告、V8 建模师评审包构建与独立验证、榜单与验证摘要更新、全量回归测试。
- 原始 PMX（全程只读，未修改、未覆盖）：
  - 路径：`<user_local_pmx>/character.pmx`
  - SHA256：`72fb539e4c83df3f164264fb7d23f6c283f3959b4fddb0acc80d8f3be9a4cf1f`
  - 本轮落盘核验时再次计算 SHA256，与上述值完全一致；评审包内 `SHA256SUMS.json` 所列 43 个文件哈希亦逐一与磁盘相符。
- 许可与红线声明：模型仅供本地诊断与内部评审，不二次配布、不拆件改造其他模型、不商用。未对外发送任何文件，未公开配布修改版模型，未做付费操作。

---

## 1. 结论速览（完成项与未完成项分开）

### 1.1 本轮已经完成并有新跑证据的事项

1. **三方案盲评（原版 / V5 / 回拉 t=0.93）的 medium/high 置信度口径错误已更正并落盘**，相关 JSON、Markdown、验证摘要与榜单注释已同步修正并断言复核。
2. **V8 vs V5 的参考图 R（原版权重外观）锚定盲评已完成解码、统计与成文**：
   - 合并全部 16 票：**V8 更像 R 4 票、V5 更像 R 0 票、平局 12 票**；pair-win 点 V8 10.0、V5 6.0。
   - 全部 4 张非平局票都投给 V8，两人对同一案的候选身份选择**从未对立**（对立数 0，逐案一致率 6/8）。
   - medium/high 置信度子集 `n=4`（全部来自评审 2，均为 medium）：V8 1、V5 0、平 3；评审 1 的 medium/high 子集为 `n=0`（其 8 票全为 low），**不是「6 平」**；high 档合并 `n=0`。
   - 几何对照：8 个姿态中 V8 相对 R 的区域顶点 RMS 位移全部小于 V5，单案降幅恒定在约 **17.3041%**（min `17.304103004317561%`、max `17.304103004318094%`、mean `17.304103004317783%`）。
3. **V8 建模师评审包已构建并逐项实测通过**（目录：`results_minimal_weight_v8_checkpointed\review_package\`）：
   - 独立 PMX 副本仅 78 字节变化、20 个顶点权重变化且全在 active 集合内，独立 MMD Tools 解析器交叉验证通过；
   - 把原版权重打回 V8 副本后生成文件与原 PMX **逐字节一致**（SHA256 相同）；
   - `before_after.blend` 在全新无头 Blender 5.1.1 进程从磁盘打开验证：真实 Armature 修改器蒙皮（非形态键快照）、一键回滚原版权重误差 `0.0` 且幂等、V8 往返误差 `0.0`、内嵌脚本自包含不依赖本机 `E:\` 路径；
   - 5 个代表姿态各配「无红标灰模自然度图」与「同机位碰撞红面证据图」，另附两套盲评原图与报告副本、CSV 回归表、权重 diff、建模师签收模板与 43 文件哈希清单。
4. **全量单元测试新鲜通过**：`python -m unittest discover -v` 输出 `Ran 32 tests in 33.124s` / `OK`。

### 1.2 本轮没有完成、也不能据此宣称完成的事项

- **阶段 02 未完成。** 当前状态是「V8 已通过数值、Blender 全网格与 AI 参考保真度方向性检查，评审包已备好待建模师/人工签收」，不是阶段 02 验收通过。
- **AI 盲评不等于人工或建模师认可。** 参考锚定盲评回答的是「谁更像原版权重外观 R」，不回答「谁更好看」；且 12/16 为平局、medium/high 仅 4 票，信号方向明确但幅度温和、统计强度有限。
- **原生 MMD 未验证**：本机没有 MikuMikuDance / PMX Editor / nanoem，未做原生环境运行测试。
- **连续运动安全未证明**：目前证据是 63 训练姿态、96 搜索姿态与 4 组合计 4532 个离散/随机验证姿态，以及 Blender 363 个整数姿态，不构成连续轨迹无自交的数学或工程证明。
- **另外两个不同拓扑角色未验证**：全部结果仅在达妮卡左肘成立，跨角色泛化未做。
- **权重形态仍有保留项**：V8 在 Blender 363 中虽有 18 个 `area` 状态（全部由原版 `collision` 解掩而来、且这 18 案的 `min_area` 全部优于原版），但 `angle_p95` 均值仍高于原版（`17.9559°` vs `16.7180°`），363 案中仍有 **294 案** `angle_p95` 高于原版。
- **长期记忆旧条目未改写**：`source=user` 的旧记忆《达妮卡左肘局部权重修复试验结论》仍写「当前最佳 V5」，已与后续证据冲突。因属 `source=user` 记录，在用户明确确认改写前保持原样，也未另建冲突副本。

---

## 2. 候选路线回顾与 V8 定位

### 2.1 各候选在「数值门槛 / Blender 363 / AI 盲评」三条线上的位置

| 候选 | 数值与 Blender 检查 | 既有 AI 盲评结论 | 当前定位 |
|---|---|---|---|
| 原版 `original` | Blender 363 全网格相交 2405 对、144 案 `collision`；局部验证集亦大量相交 | 非锚定审美盲评中评审 1 极偏爱原版（6:0 胜 V5、6:0 胜回拉），评审 2 极反感原版（1:5 负于 V5、1:5 负于回拉） | 参考锚点 R；**灰模看不出内部穿插**，不能因外观票高就当可交付解 |
| V5 `quality_zero_regression_v5` | 4532 数值姿态与 Blender 363 通过 | 对原版非锚定盲评：V5 **0 胜**、原版 **10 胜**、平 **2**（`experiment_leaderboard.json` 原文：`two independent AI blind reviews score candidate 0 wins, original 10 wins, ties 2`） | 已否决为视觉终稿；作为最小偏离基准与盲评对照 |
| V6 `fold_polish_v6` | 通过数值与 Blender 检查 | 对 V5 盲评：V5 **6 胜**、V6 **2 胜**、平 **4**（折角 p95 改善不等于视觉改善） | 已否决为相对 V5 的视觉升级 |
| 回拉 `pullback_v5_to_original_t093`（把 V5 改动均匀回拉 7%） | 数值与 Blender 通过、无更差 status | 三方案盲评显示与 V5 几乎分不开（两人各 5/6 平） | 未证明优于 V5；说明在 V5 附近做「均匀回拉」调不出外观质变 |
| V8 `minimal_weight_deviation_v8` | 4532 独立数值姿态全过；Blender 363 全网格相交 **0**、局部相交 **0**、比原版更差 status **0 案** | 对 V5 参考图 R 锚定盲评：方向性支持 V8 更接近原版外观 R（4:0 非平，12 平） | **本轮推进为建模师评审包候选**；仍待人工/建模师与原生 MMD 验收 |

### 2.2 为什么放弃「均匀回拉」、转向 V8 的非均匀结构

原版 20 个 active 顶点（`region` 共 24 点，其中 4 个非 active 点为 `13718`（槽位骨 `[132,131]`）与 `13759/13788/13789`（槽位骨 `[133,135]`），不持有 129/133 对）的 133 对 129+133 份额呈明显双峰：

- `LOW129` 簇：133 份额约 `0.046–0.223`（更跟随左腕捩 129）；
- `HIGH133` 簇：133 份额约 `0.75–0.94`（更跟随左肘 133）。

穿插来自两簇交界处在深屈肘+扭转下的相对错位折叠。V5 把份额向中段揉匀，消除了穿插，但把原版的折槽/小凸唇结构一并抹平，导致自由审美盲评输给原版（评审 1 尤其明显）。

「均匀回拉 t=0.93」只把 V5 的改动整体缩小 7%，本质上仍保留 V5 对整排 active 点的均匀揉平方向，所以三方案盲评里评审 2 以 high confidence 连投 4 张平局票（Case 1、4、5、6 的 `v5_vs_pullback` 均为 `[high]` 平局），证明均匀缩放改动量无法恢复 V8 想要的差异。

V8 的思路是**非均匀守门 + 最小权重偏离**：只在维持簇间必要分离的「守门」顶点上保留较大偏离，其余顶点尽量退回原版权重（只重分配骨 129 左腕捩与骨 133 左ひじ 的份额，不动其他骨槽位、不动区域外权重、非负且行和归一）。它的目标不是比 V5「更好看」，而是**在 0 相交与零质量退步硬约束下尽量保留原版 R 的外观特征**。

---

## 3. 三方案盲评 medium/high 口径更正记录（含本轮新核准的细节）

### 3.1 错误内容与正确数值

早期口头总结与手写分析里，曾把「评审 1 的 `v5_vs_pullback` medium/high 子集」误写成「6 平」（或隐含 6 组全平）。

核对 `results_pullback_probe/review_blind_three_way/blind_review_results.json` 的 `confidence_stratified` 后确认：

- **R1 的置信度是按对比组（pair）分开的，不是整个评审 1 全 low**：
  - `original_vs_v5`：R1 全部 6 票都是 medium/high（其中 high 4 票、medium 2 票），比分原版 6 / V5 0 / 平 0（`n=6`）。
  - `original_vs_pullback`：R1 全部 6 票都是 medium/high（其中 high 4 票、medium 2 票），比分原版 6 / 回拉 0 / 平 0（`n=6`）。
  - `v5_vs_pullback`：R1 全部 6 票都是 **low**（low_only `n=6`），因此 medium/high 子集是 **`n=0`、V5 0 / 回拉 0 / 平 0**，不是「0 胜 0 胜 6 平」。
- **R2 的 `v5_vs_pullback`**：medium/high 子集 **`n=6`**，为 **V5 1 / 回拉 0 / 平 5**（其中 high_only `n=4` 且 **4 票全是平局**；唯一 V5 胜票在 Case 2 为 medium）。
- **两人合并 `v5_vs_pullback` 全部 12 组**：V5 **1 胜**、回拉 **1 胜**、**平 10**（1:1:10）。唯一两张非平票都在 **Case 2（120°, twist +45°）**，且方向相反：R1 以 low 选回拉，R2 以 medium 选 V5。
- 因此正确结论是：**medium/high 档下 `v5_vs_pullback` 只有 R2 的 6 票进入统计（V5 1 / 回拉 0 / 平 5），R1 在该对比对的 medium/high 档是 `n=0`（没有票落入该档）**。这不影响「回拉与 V5 近同、不是已证实视觉升级」的结论——R2 的 4 张 high 票全平，本身就是高置信度的「分不出差别」证据。

### 3.2 已修改并核验的位置

1. `analyze_three_way_blind.py`：`write_markdown` 结论第 1 条已改为准确表述，重跑脚本生成 `THREE_WAY_BLIND_REVIEW_REPORT.md` 与 `blind_review_results.json`，断言 `'n=0' in md and '11 平' not in md` 通过。
2. `results_pullback_probe/verification_summary.json`：`reviewer_1` 块的 `v5_vs_pullback` 为 `[0, 1, 5]`，`v5_vs_pullback_medium_high_confidence_only` 为 `[0, 0, 0]`，`v5_vs_pullback_medium_high_confidence_n` 为 `0`。
3. `experiment_leaderboard.json`：`pullback_v5_to_original_t093` 条目 `reviewer_1.note` 已明确写明「all 6 **v5_vs_pullback** comparisons from reviewer 1 are low confidence, so reviewer 1 medium/high subset has n=0」，限定词准确。
4. 评审包内 `MODELER_REVIEW_README.md` 第 44 行的更正说明同样明确限定为 `v5_vs_pullback`；包内复制的三方案报告副本与源报告一致（已纳入 `SHA256SUMS.json` 核验）。

### 3.3 三方案盲评协议审计保留项

- 映射 seed：`291345871`；R1 task `a230e8c9fe66a6324`（`subagent_tokens=224766`，`tool_uses=12`，`duration_ms=149657`）；R2 task `a9fbeceba29226150`（`subagent_tokens=325315`，`tool_uses=12`，`duration_ms=163502`）。
- 两人 `tool_uses` 均等于「6 图各 Read 一次共 12 次」的预期，但完整工具目标 transcript 未审计（`targets_unaudited`），不能独立证明评审从未访问映射文件。
- 跨评审选择在原始字母层面不可直接合并（映射逐案打乱），报告统一在解码后的身份层面对齐；两人对「修复家族 vs 原版」的审美完全相反：
  - R1：`original_vs_v5` 原版 6:0，`original_vs_pullback` 原版 6:0（偏好浅、宽、舒展的内侧折面）；
  - R2：`original_vs_v5` V5 5:1，`original_vs_pullback` 回拉 5:1（偏好收窄的 V 折、小凸唇与夹角收口，认为原版把褶皱抹平成直斜面）。
  - 这说明**自由审美盲评的胜负强烈依赖评审个体的褶皱审美模型**，不能靠投票多数宣布客观优劣；这也是转向参考图 R 锚定盲评的直接动机。

---

## 4. V8 vs V5 参考图 R 锚定保真度盲评（本轮核心视觉证据）

### 4.1 实验协议

- **问题定义**：不给「什么叫好看」下定义，只问「在相同模型、姿态、机位、光照下，X 和 Y 哪一个更接近参考图 R（原版权重）的外观」。
- **图像**：8 个姿态，每张 `1240×1700`，三行分别为 `R (reference)`、`X`、`Y`，每行左右两个视角（`ax` 视角与 `cross*0.75 + ax*0.35` 视角）。
  - 相机对每个姿态由 R 的包围盒中心与适配尺度固定，R/X/Y 三行共享同一相机与光照，避免相机抖动造成假差异。
  - X/Y 槽位逐案随机：V8 恰好出现在 X 槽 **4** 次（脚本断言 `x_is_v8_count == 4`），映射 seed `2026122309`。
  - 其中 6 个姿态来自既有姿态池，另 2 个额外姿态（`66.5,-33.5` 与 `97.5,27.5`）在生成图片前先做数值预检：V8 局部碰撞均为 0、五类质量退步均为 0（结果写入 `blind_mapping.json` 的 `extra_pose_numeric_precheck`）。
- **评审隔离**：两名独立子代理（`reviewer_1`、`reviewer_2`）只拿到 8 张图片路径，要求每图仅 Read 一次；映射表只保存在 `organizer_only\blind_mapping.json`。解码由组织者脚本 `analyze_reference_anchored.py` 按各案 `mapping` 列表完成（严禁跨 Case 按 X/Y 字母合并）。

### 4.2 逐案映射与解码结果

说明：`原版局部相交对数` 为纯 LBS 下 `local_collision_pairs` 的局部面片对数（与 Blender 363 中对应整数姿态数值一致，见第 6 节核对）；RMS 单位为模型坐标单位（与 `pose.py` 的 `P` 一致），统计范围为修复区域上下文顶点集（`make_reference_anchored_blind.py` 中 `context` 面集顶点）。

| Case | Flex (°) | Twist (°) | 原版局部相交对数 | 槽位 X / Y | R1 选择 [置信度] | R2 选择 [置信度] | V5 / V8 对 R 的 RMS | V8 相对 V5 的 RMS 降幅 |
|---:|---:|---:|---:|---|---|---|---|---|
| 1 | 66.5 | -33.5 | 0 | v5 / v8 | v8 [low] | 平 [medium] | 0.072107 / 0.059629 | 17.3% |
| 2 | 120 | 45 | 25 | v8 / v5 | v8 [low] | v8 [medium] | 0.113892 / 0.094184 | 17.3% |
| 3 | 120 | -45 | 27 | v8 / v5 | 平 [low] | v8 [low] | 0.113892 / 0.094184 | 17.3% |
| 4 | 73 | -45 | 4 | v8 / v5 | 平 [low] | 平 [medium] | 0.078226 / 0.064690 | 17.3% |
| 5 | 104.5 | -45 | 16 | v5 / v8 | 平 [low] | 平 [medium] | 0.103985 / 0.085991 | 17.3% |
| 6 | 90 | 45 | 14 | v5 / v8 | 平 [low] | 平 [low] | 0.092992 / 0.076901 | 17.3% |
| 7 | 97.5 | 27.5 | 16 | v8 / v5 | 平 [low] | 平 [low] | 0.098875 / 0.081766 | 17.3% |
| 8 | 88.5 | -30 | 14 | v5 / v8 | 平 [low] | 平 [low] | 0.091767 / 0.075888 | 17.3% |

注：上表 RMS 按精确值四舍五入到 6 位小数展示（已逐行与 `blind_review_results.json` 的 `geometry_by_case` 核对一致）；8 案 `v8_rms_reduction_vs_v5` 全部落在 `[0.17304103004317561, 0.17304103004318094]` 内。

解码核对要点：
- Case 1：X=v5、Y=v8，R1 选字母 Y → 解码为 **v8**（low）；R2 选 tie（medium）。
- Case 2：X=v8、Y=v5，两人均选字母 X → 解码均 **v8**（R1 low、R2 medium）。
- Case 3：X=v8、Y=v5，R1 tie（low），R2 选字母 X → **v8**（low）。
- 若误按字母跨案合并，会把 Case 1/5/6/8 的字母选择方向弄反；本轮所有统计均经 `decode_reference_review(raw, mapping_list)` 逐案解码。

### 4.3 比分与子集汇总

pair-win 点计法：胜 1 分、平 0.5 分、负 0 分（两人合计每案共 4 点）。

| 统计口径 | n | V8 更像 R | V5 更像 R | 平 | V8 / V5 pair-win 点 |
|---|---:|---:|---:|---:|---|
| 评审 1 全部 | 8 | 2 | 0 | 6 | 5.0 / 3.0 |
| 评审 2 全部 | 8 | 2 | 0 | 6 | 5.0 / 3.0 |
| 两人合并全部 | 16 | **4** | **0** | **12** | **10.0 / 6.0** |
| 评审 1 medium/high | **0** | 0 | 0 | 0 | 0.0 / 0.0（无票落入，非平局） |
| 评审 2 medium/high | 4 | 1 | 0 | 3 | 2.5 / 1.5 |
| 两人合并 medium/high | 4 | **1** | **0** | **3** | 2.5 / 1.5 |
| 两人合并 high | **0** | 0 | 0 | 0 | 0.0 / 0.0（无票落入） |
| 原版局部相交 = 0 子集（仅 Case 1）合并 | 2 | 1（R1 low） | 0 | 1（R2 medium） | 1.5 / 0.5 |
| 原版局部相交 > 0 子集（Case 2–8）合并 | 14 | 3 | 0 | 11 | 8.5 / 5.5 |
| 评审 1 原版相交 = 0 / >0 子集 | 1 / 7 | 1 / 1 | 0 / 0 | 0 / 6 | — |
| 评审 2 原版相交 = 0 / >0 子集 | 1 / 7 | 0 / 2 | 0 / 0 | 1 / 5 | — |

跨评审一致性：
- `agreement_count = 6`（6/8 逐案 `choice_identity` 一致：Case 2/4/5/6/7/8 一致，Case 1 与 Case 3 为「一人选 V8、一人平」的部分分歧）。
- `opposing_identity_choices_count = 0`：没有任何一案出现「一人选 V8 更像 R、另一人选 V5 更像 R」的对立判断。
- 两人合计 medium/high 档的 4 票全部是 medium（Case 1 R2 平、Case 2 R2 V8、Case 4 R2 平、Case 5 R2 平），没有任何 high 票；评审 1 未贡献任何 medium/high 票。

### 4.4 评审文字理由中的关键一致发现

1. **V8 比 V5 更接近 R 的具体来源（Case 2 两人互相印证）**：
   - 在 `120°, +45°`（原版局部相交 25 对的最深折叠姿态之一），两人都认为 V5 在肘内侧折槽口多出了更突兀的小尖角/碎面感，折槽连续性较差；V8 的内角过渡更平顺连贯、更接近 R 的折面形态。
   - 这是唯一获得 medium 档非平支持的一票（R2 Case 2 medium 选 V8，R1 同案 low 选 V8）。
2. **两个候选相对 R 共享同一个系统性外观偏差，且这个共同偏差大于 V8 与 V5 之间的差别**：
   - 两人独立指出，无论 V5 还是 V8，相对 R 都出现肘内角前缘微凹/小凸唇位置或形态不同、折槽明暗过渡带与 R 不一致的共同特征。
   - 两人对「R 的折槽比候选宽还是窄」的明暗感知方向相反：R1 描述候选折槽比 R 宽，R2 描述候选把 R 的宽柔和折面压成窄深暗线。两人描述用词相反，但指向同一结论——**两候选彼此非常接近，并且共享同一个偏离 R 的方向**。
   - 这也解释了三方案自由审美盲评里 R2 为什么能给 V5 和回拉连投 4 张 high 平局：在只看灰模折面明暗时，修复家族相对原版的共同形态变化远大于其内部微调。

### 4.5 协议审计（诚实记录已证与未证部分）

| 评审 | task_id | subagent_tokens | tool_uses | 预期 tool_uses | duration_ms | 工具目标是否审计 |
|---|---|---:|---:|---:|---:|---|
| reviewer_1 | `ae604d7410885926e` | 94,896 | 8 | 8 | 211,685 | 否（`tool_targets_audited: false`） |
| reviewer_2 | `ae346bdbb5e7b8c0d` | 191,920 | 8 | 8 | 478,563 | 否（`tool_targets_audited: false`） |

- 已证实：两人自报用量中的 `tool_uses` 均恰好等于「8 张图各 Read 一次」的次数，且原始回答可解析、Case 覆盖完整。
- 未证实：未逐条审计完整工具调用目标列表，因此「评审没有读 `organizer_only` 映射文件」属于协议约束 + 计数吻合，而非独立密码学级证明。结论权重按此限制对待。
- `blind_mapping.json` 原封未动（seed `2026122309`，生成脚本使用 `exist_ok=False` 防覆盖）。

### 4.6 对这场盲评的平衡解读（不能吹过，也不能漏掉）

- **支持 V8 的部分**：在「像不像原版外观 R」这个明确定义的问题上，V8 拿到全部 4 张非平票、0 张反对票、0 次跨评审对立，唯一 medium 档非平票也在 V8 一侧，且与 8/8 案几何 RMS 位移一致更小（降幅 17.3041%）方向一致。但按最朴素的符号检验口径看，4 张非平票全部偏向同一侧的单侧二项概率为 `C(4,4)/2^4 = 1/16 = 0.0625`（即便忽略平局，也未达到 `p < 0.05` 的常规显著性线；且两评审并非严格独立同分布随机样本，该数字只作直观强度参考）。因此只能称「方向性支持」，不能称「统计显著的视觉大胜」。
- **限制其外推的部分**：
  1. 12/16 平局、high 档 `n=0`，两人多数情况下肉眼难分辨 V8 与 V5 的差异；
  2. R 是「原版权重外观」，而原版在相同/相近姿态存在局部与全网格穿插（Case 2 局部 25 对、Case 3 局部 27 对）；盲图是灰模表面渲染，不显示内部面片穿插。「更像 R」是保真度指标，不自动等于「无穿插且更好看」；
  3. V8 和 V5 一样，相对 R 仍有共享的外观偏移，并没有把原版的褶皱原样复原。
- **与自由审美盲评如何调和**：自由审美盲评里「修复家族 vs 原版」分歧极大（R1 爱原版、R2 爱修复），而锚定盲评里「谁更像原版」方向一致偏 V8。两者不矛盾：V8 是**比 V5 更保守、更接近原版形态纹理的最小侵入修复**，适合交给建模师在「能接受多少原版折面变化」的前提下做人工裁决，而不是替建模师拍板。

参考盲评产出文件：
- 报告：`<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\review_reference_anchored_vs_v5\REFERENCE_ANCHORED_BLIND_REPORT.md`
- 机器可读结果：`...\review_reference_anchored_vs_v5\blind_review_results.json`
- 原图与组织者专用文件：`...\review_reference_anchored_vs_v5\images\case_01.png` 至 `case_08.png`；`...\organizer_only\blind_mapping.json`、`reviewer1_raw.json`、`reviewer2_raw.json`、`review_meta.json`、`pose_geometry_distance_to_R.json`

---

## 5. V8 权重完整性与独立数值 4532 姿态证据

来源：`results_minimal_weight_v8_checkpointed/verification_summary.json` 与 `candidate.npz`（SHA256 `1f25766dc61645bee752eca9a3f7507509bf525f00077b7a74922815ad840c98`）。

- 权重结构完整性：`outside_region_and_non_129_133_slots_unchanged = true`（修复区域外顶点与区域内非 129/133 槽位逐元素不变）；`min_weight = 0.0`（非负）；`max_row_sum_error = 4.470348358154297e-08`。
- 退步判定阈值：`THRESHOLDS = {"area": 1e-6, "compression": 1e-6, "stretch": 1e-6, "angle": 0.005, "marked": 1e-6}`。
- V8 搜索只使用 96 个搜索姿态；以下 4 组验证集（含 seed `20261227` 的 2000 个全新随机姿态）**均未参与搜索**：

| 独立验证集 | 姿态数 | V8 局部碰撞对总数 | 原版局部碰撞对总数 | 结构违规案数 | 五类质量退步（area/compression/stretch/angle/marked） | 数值门槛通过 |
|---|---:|---:|---:|---:|---|---|
| `integer_363` | 363 | 0 | 2405 | 0 | 0 / 0 / 0 / 0 / 0 | 是 |
| `dense_1205` | 1205 | 0 | 7937 | 0 | 0 / 0 / 0 / 0 / 0 | 是 |
| `independent_offaxis_964` | 964 | 0 | 6352 | 0 | 0 / 0 / 0 / 0 / 0 | 是 |
| `fresh_random_2000_seed_20261227` | 2000 | 0 | 13066 | 0 | 0 / 0 / 0 / 0 / 0 | 是 |
| **合计** | **4532** | **0** | — | **0** | **全 0** | **全过** |

保留局限：4532 仍是离散采样。深屈肘附近的连续过渡轨迹是否存在窄区间穿插，离散采样不能给出完备证明。

---

## 6. Blender 5.1.1 全网格 363 整数姿态实测证据

### 6.1 全网格 BVH 相交与状态分布

来源：`blender_363` 与 `blender_full_363.json`。原版姿态与候选姿态在同一 Blender 5.1.1 环境、同一网格（63270 顶点 / 72660 面）上实测，V8 数值对拍误差最大 `8.503568716737483e-06`。

| 指标 | 原版权重 | V8 权重 |
|---|---:|---:|
| 全网格相交三角形对总数（363 案累加） | **2405** | **0** |
| 局部相交对总数 | — | **0** |
| `no_flag` | 132 | 210 |
| `review` | 63 | 135 |
| `area` | 24 | 18 |
| `collision` | 144 | **0**（JSON `status_counts` 省略 0 值键，合计 210+135+18=363 核对无误） |
| 比原版 status 更差的案数（严重度 `no_flag < review < area < collision`） | — | **0** |

### 6.2 18 个 `area` 状态的性质（为什么不是退步）

- 这 **18 个 `area` 案在原版里全部是 `collision` 状态**（`area_status_cases: 18`）。
- 状态优先级为 `collision > area > review > no_flag`（`phase.py` 中 `status='collision' if pairs else 'area' if (rel<.10).any() else 'review' if risky.any() else 'no_flag'`）。原版这些姿态先被碰撞判为 `collision`，遮挡了本来就存在的 `rel_area < 0.10`（局部三角形面积低于静止面积 10%）条件；V8 消除碰撞后，`area` 条件被「解掩」显示出来。
- 这 18 案的面积指标本身相对原版退步数为 **0**（`area_metric_worse_than_original_among_area_status_cases: 0`）：每一案的 `min_area` 都比原版同一姿态更高。

### 6.3 折面形态代价指标对比（363 整数姿态均值/汇总）

| 指标 | 原版 | V5 | 回拉 t=0.93 | V8 | 解读 |
|---|---:|---:|---:|---:|---|
| `fold_cost`（超额折叠代价） | 0（基准） | 403.58 | 353.97 | **169.65** | V8 额外折叠累积远低于 V5 与回拉 |
| `geometry_cost` | 0（基准） | 1.84535 | 1.59605 | **1.26197** | 同上，V8 形变偏离代价最小 |
| `penalty` | 0（基准） | 0.0251953 | 0.0217914 | **0.0178296** | V8 综合罚项最小 |
| `mean_angle_p95`（平均 95 分位折角变化） | **16.718°** | 21.112° | 20.225° | **17.956°** | V8 最接近原版，但仍比原版高 1.238° |

- 诚实保留项：`angle_p95` 在 **363 案中有 294 案仍高于原版**。`fold_cost` 是相对原版的超额度量，它大幅下降不代表折角分布与原版完全重合。
- 数值阈值中的 `angle` 退步判定（`1e-6 / 0.005` 口径按五类 `deformation_metrics` 定义）在 4532 与 Blender 363 中均为 0，与「`angle_p95` 分布尾部仍有差异」是两个不同统计口径，不能互相替代，故两条都如实列出。

---

## 7. V8 建模师评审包：内容与实测验证结果

评审包根目录：
`<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\review_package\`

入口说明文档：包内 `MODELER_REVIEW_README.md`（中文，含操作步骤、验证数字、盲评结论、medium/high 更正说明与许可限制）。

### 7.1 独立 PMX 副本与交叉解析验证

- 文件：`Danica_ElbowV8_Candidate.pmx`
- SHA256：`e2c4794093f583bd47ef75bfc63dc517ee783408923b7a2880e295b838ae5044`
- 文件大小：6,347,004 字节，与原 PMX 等大；全字节比对仅 **78 字节**不同。
- 用 `patch_pmx_weights` 直接在原字节缓冲区写入 129/133 槽位浮点值（不改骨索引、不改 BDEF2/BDEF4 权重类型、不改顶点/面/骨骼顺序）。
- 独立解析器：`verify_pmx_copy.py`（不复用本项目的 `I/W` 展开缓存，直接加载 MMD Tools 自带 `mmd_tools/core/pmx` 解析器重读两份 PMX），并检查字节流完整消费（读取位置 == 文件字节数）、验证前后磁盘原/候选 SHA256 不变。
- 交叉解析结果（`pmx_cross_parser_check.json`）：`passed = true`；变化顶点数 **20**，`changed_vertex_indices` 恰为 20 个 active 顶点（全部在允许集合内）；面序列相等、四列骨索引逐列相等、顶点位置最大差 **`0.0`**、权重非负且归一（行和误差阈值 `<2e-6`）。
- 与原版字节 diff 得到的顶点集合一致。
- 回测工具自身正确性：用 `verify_pmx_copy.py` 回测此前 V5 的 PMX 副本（`results_quality_zero_training/pmx_copy/cross_parser_check_reverified.json`），11 个金标准共有字段（含 `max_weight_difference_vs_original=0.34852951765060425` 等浮点精确值）与原 `cross_parser_check.json` 逐位相等，原金标准文件未改动（仅在回测新文件中另加 `reverification_note` 说明字段）。
- 附带可删除的回滚副件：`rollback_check/RolledBack_PMX_byte_identical_to_original.pmx`。它是把 `data.W` 通过同一补丁函数写回 V8 副本生成的文件，与原 PMX **逐字节一致**（SHA256 同为 `72fb539e…`，交叉解析变化顶点 0、权重最大差 `0.0`），证明补丁通道可逆且没有暗改文件其他部分。仅供核对，建模师日常使用不需要它。

### 7.2 `before_after.blend` 全新进程实测（Blender 5.1.1 无头）

- 文件：`before_after.blend`，SHA256 `b423d3e69e35b54fd9c47de5a48e5967fbac8425db5b6363bbf0d6c8999aa5f0`，保存于 rest pose（未摆姿势覆盖初始状态），`compress=True`。
- 验证方式：构建与验证分离——`verify_saved_v8_blend.py` 在**全新的 `blender -b --factory-startup --disable-autoexec --python-exit-code 1 <blend路径> --python verify_saved_v8_blend.py` 进程**中从磁盘打开该 `.blend`（断言 `bpy.data.filepath` 等于目标路径），验证全程不保存 `.blend`，结束后断言 `.blend` 与原 PMX 磁盘哈希均未变。
- 对象与蒙皮结构实测：
  - 网格对象 `达妮卡_mesh`（63270 顶点、72660 面），骨架对象 `达妮卡_arm`，Armature 修改器 `mmd_armature`（`show_viewport=True`，`object` 指向 `达妮卡_arm`）；
  - 实时权重写在真实骨骼同名顶点组 `左腕捩`（骨 129）与 `左ひじ`（骨 133）上；
  - 惰性备份组 `ROLLBACK_左腕捩` / `ROLLBACK_左ひじ` 存原版权重，`V8STORE_左腕捩` / `V8STORE_左ひじ` 存 V8 权重——这些前缀名不匹配任何骨骼，Blender 不会让它们参与蒙皮（已通过关闭/恢复形变实测确认）；
  - 初始实时组 V8 权重对目标数组最大误差 **`2.871e-8`**。
- 活性蒙皮验证（排除形态键/快照造假）：关掉 Armature 修改器视口开关后网格坐标与静止 `P` 的最大差为 **`0.0`**，重新打开后相对 V8 LBS 差恢复为 **`0.0`**。
- 4 个代表姿态下 V8 形变对 NumPy LBS 的最大误差在数值精度内一致；执行内嵌 `ROLLBACK_to_original.py`（一键回滚原版）后：
  - 全网格 63270 顶点权重最大误差 **`0.0`**；
  - 连跑第二遍的幂等性误差 **`0.0`**；
  - 回滚后的形变对原版 NumPy LBS 最大误差 `4.20e-6`–`7.22e-6`（纯 LBS 数值容差内）；
  - 回滚后形变与 V8 形变最大顶点差 `0.131–0.207`，证明回滚确实切换了形变，且幅度与参考盲评的 V8 max_disp 一致；
- 再执行 `APPLY_V8_candidate.py` 切回 V8：组权重误差回到 `2.871e-8`，形变往返最大顶点差 **`0.0`**。
- 内嵌文本自包含性：`.blend` 内嵌 4 个脚本（`APPLY_V8_candidate.py`、`ROLLBACK_to_original.py`、`POSE_PRESETS.py`、`README_建模师必读.txt`），只用 `bpy/math/mathutils` 与硬编码的局部顶点权重表，**不读取 `E:\` 盘或本项目路径**，建模师换电脑也能直接运行。另用 `POSE_PRESETS.py` 实测摆到 `120,45`（对 LBS 误差 `4.76e-6`）与 `0,0`（误差 `3.81e-6`）均正常；所有 pose bone constraints 与 IK 在脚本/验证中显式 mute，避免原骨架约束干扰纯旋转 LBS 对照。
- 机器可读验证记录：包内 `blend_rollback_verification.json`（`passed: true`）、`blend_build_report.json`、`blend_verify.log`（含 `VERIFY_SAVED_BLEND_OK`）、`blend_build.log`。

### 7.3 视觉评审材料（无红标外观与碰撞证据分开、同机位成对）

位于 `review_package\visual_review\`：

1. `clean_grey_no_red\`（5 张）：5 个代表姿态的干净灰模图，**不标红面**，供建模师先凭外观判断折面自然度，不被红标先入为主。
2. `collision_evidence_red_faces\`（5 张）：与上面 5 张**机位、光照、相机完全一致**的碰撞证据图，把 `local_collision_pairs` 涉及的面标红 `(220,30,40)`，直观展示原版在哪里内部穿插、V5/V8 如何消除。

5 个姿态的实测局部相交对数（纯 LBS 局部指标，与 Blender 363 中对应整数姿态逐项一致）：

| 姿态 flex, twist (°) | 原版局部相交对数 | V5 局部相交对数 | V8 局部相交对数 | 说明 |
|---|---:|---:|---:|---|
| `66.5, -33.5` | 0 | 0 | 0 | 原本就不穿插的对照姿态（也是参考盲评 Case 1，唯一 V8 与 R 在该案产生 low/medium 非平/平分歧的零碰撞案） |
| `120, 45` | 25 | 0 | 0 | 深屈+正扭；原版 26 个面涉红（一对两面，共享面数可少于对数）；参考盲评 Case 2，唯一 medium 非平票所在案 |
| `120, -45` | 27 | 0 | 0 | 深屈+反扭；参考盲评 Case 3 |
| `104.5, -45` | 16 | 0 | 0 | 中间屈度+反扭；参考盲评 Case 5 |
| `90, 45` | 14 | 0 | 0 | 直角屈+正扭；参考盲评 Case 6 |

- 自查看图记录：已用 Read 打开检查 `120,45` 的 clean 与 collision 两张成对图，排版、标题、视角对应与红面落点（肘窝内侧穿插区）确认无误。图像在肘部裁切上下文边界处可见灰色截面，这是只渲染邻接上下文面集的正常边界，不是模型破洞；README 中已向建模师说明。
- 另外两套完整盲评材料也复制进包内，便于建模师自己当「第三评审」而不受 AI 结论左右：
  - `visual_review\reference_anchored_v8_vs_v5\`（8 张 R 锚定原图与报告副本）；
  - `visual_review\three_way_blind_images_original_v5_pullback\`（三方案盲评原图与已更正报告副本）。
- 建模师签收模板：`modeler_review_signoff_template.csv`（当前未填写，`human_modeler_signoff_completed: false`）。

### 7.4 包完整性清单

- `SHA256SUMS.json` 记录包内 **43 个文件**的 SHA256（排除清单自身）。本轮收尾已重新计算这 43 个文件磁盘哈希并逐一比对，**43/43 全部相符**。
- 权重与回归明细表：
  - `weights.diff`：unified diff 文本格式逐点权重差异；
  - `weights_region_slots.csv`：区域顶点槽位权重对照；
  - `regression_blender_363.csv`：Blender 363 **逐案**明细（来自 `blender_full_363.json` 的 `cases` 列表；注意 `integer_363.json` 的 `cases` 字段是整数计数，不能当列表用）；
  - `numeric_gate_summary.csv`：4 组共 4532 数值姿态的汇总门槛表（按汇总口径如实命名，不伪装成 4532 行逐案表）。
- 哈希防呆：评审包外的本工作报告不影响 `SHA256SUMS.json`；若日后改动包内任何文件，必须同步重算 `SHA256SUMS.json`。

---

## 8. 本轮新增/修改脚本、测试与踩坑记录

### 8.1 主要脚本（均位于 `danica_local_repair\`）

- 交叉解析验证工具（TDD 先写失败测试后实现）：
  - `verify_pmx_copy.py`、`test_verify_pmx_copy.py`（5 项测试全过）
- 参考锚定盲评生成、分析与测试：
  - `make_reference_anchored_blind.py`（生成 8 张盲图与 `organizer_only/blind_mapping.json`，seed `2026122309`）
  - `analyze_reference_anchored.py`、`test_analyze_reference_anchored.py`（扩充至 4 项测试全过；含 `geometry_reference_summary`、`protocol_audit`、逐案 `mapping` 列表解码）
- 评审包构建与独立验证：
  - `build_v8_pmx_and_tables.py`（PMX 副本、回滚副本、diff、CSV、manifest；目录已存在则拒绝覆盖）
  - `build_v8_review_blend.py` 与 `verify_saved_v8_blend.py`（`.blend` 构建与全新进程验证）
  - `make_modeler_review_visuals.py`（clean / 红面成对图与 manifest）
  - `finalize_v8_review_and_leaderboard.py`、`archive_v8_verification.py`（幂等归档 V8 验证摘要、榜单与 `SHA256SUMS.json`）
- 三方案盲评更正：
  - `analyze_three_way_blind.py`（修正结论文案并重跑）

### 8.2 本轮新跑出的验证命令输出

- 单元测试（工作目录 `danica_local_repair`）：
  - 命令：`python -m unittest discover -v`
  - 输出末尾原文：`Ran 32 tests in 33.124s` / `OK`（退出码 0；32 项包含全部旧测试、V8 搜索与质量门槛测试、参考盲评分析 4 项、交叉解析 5 项）。
- 评审包落盘复核（Python 逐文件重算 SHA256）：
  - 输出原文：`SHA256SUMS verified on disk: 43 files OK; original PMX sha256 OK`
- Blender 构建与验证调用约定：
  - 一律带 `--python-exit-code 1`，避免 Python 抛异常时 Blender 仍返回 exit 0 的假通过；
  - 同时传 `<file.blend>` 与 `--python` 时把 `<file.blend>` 放在 `--python` 之前，确保先打开目标文件；
  - 判断通过以 JSON 报告 `passed: true` 与日志内 `VERIFY_SAVED_BLEND_OK` 为准（Blender 退出前会在 stdout 末尾打印版本横幅与 `Blender quit`，用 `tail -n 3` 容易把成功标记截掉）。

### 8.3 踩坑与根因修复记录（供后续 agent 复用，避免重踩）

1. **`difflib.unified_diff` 换行**：`lineterm=""`（或默认控制行换行设置）只影响 `---`/`+++`/`@@` 控制行，内容行必须自带 `\n`。`build_v8_pmx_and_tables.py` 初版 `row_lines` 未带 `\n` 导致断言失败；修复前先核实半成品目录内只有本脚本刚写的 5 个文件，清理后重建成功。
2. **`decode_reference_review(raw, mapping)` 的参数类型**：第二个参数必须是 `blind_mapping.json` 里的 **列表** `mapping["mapping"]`（函数内部 `for row in mapping`），传整个 dict 会报 `TypeError: 'int' object is not subscriptable`。
3. **榜单主键名**：`experiment_leaderboard.json` 的 `candidates` 列表元素用 `label` 字段（如 `minimal_weight_deviation_v8`），不是 `name`；更新必须按 `label` 定位并保持幂等，不能按固定索引 append。
4. **金标准 JSON 字段精确比对**：给 `scope` 自加后缀再与金标准全字段 assert 会误伤相等性；正确做法是让金标准字段原样相等，把额外说明放进独立新字段。
5. **`integer_363.json` 的 `cases` 是整数计数**：逐案 CSV 必须读 `blender_full_363.json` 的 `cases` 列表。
6. **盲评解码禁止跨案合并字母**：三方案评审 R1 口头总结曾因跨案看字母误判「一 X 一 Y 无倾向」，实际解码后两票全是同一候选；本轮参考盲评脚本全部按 case 查表解码，并在报告中同时列出槽位 `X/Y` 与解码身份以便人工复核。
7. **置信度子集 `n=0` 的含义**：`n` 是该子集实际票数，`n=0` 是「没人投到这个置信度档」，绝不能写成「全部平局」；且同一评审对不同对比组（如 `original_vs_v5` 与 `v5_vs_pullback`）可给不同置信度，引用时必须写清是哪个对比组的置信度。

---

## 9. 距离阶段 02 验收还缺什么（待办/建议，非本轮已完成项）

按原路线图阶段 02 的门槛，以下事项仍未完成，需要相应外部条件或用户/建模师决策：

1. **人类 / 建模师结合「无红标外观 + 碰撞证据」签收（核心门槛，未做）**
   - 建议路径：建模师打开包内 `MODELER_REVIEW_README.md`，先看 `clean_grey_no_red\` 再看 `collision_evidence_red_faces\`，再打开 `before_after.blend` 用文本编辑器运行 `POSE_PRESETS.py` 或自行摆姿势，用 `ROLLBACK_to_original.py` / `APPLY_V8_candidate.py` 现场对比。
   - 重点裁决问题：V8 相对原版 R 共享的那部分「折槽明暗/小凸唇偏移」在建模师眼里属于「可接受的防穿插代价」还是「破坏原版造型」？如果是后者，V8 也应判不通过，回到权重结构（例如引入其他辅助骨或改变非 active 区域策略——但那会超出当前「只动 129/133 对」的边界，需重新授权）。
   - 签收记录填入 `modeler_review_signoff_template.csv`。
2. **原生 MMD 环境验证（未做，环境受限）**
   - 需要有 MikuMikuDance（及对应 DirectX/运行库）或 PMX Editor 的环境加载 `Danica_ElbowV8_Candidate.pmx`，检查权重类型（BDEF2/SDEF 保持原样）、变形层级、物理/骨骼辅助关联与运行姿态表现。
   - 候选 PMX 仅供本地诊断，不要公开配布。
3. **连续运动安全证明（未做，当前仅有离散证据）**
   - 现有证据为 4532 个独立数值姿态（含 2000 随机）与 Blender 363 整数姿态全网格相交为 0。
   - 若要向「连续运动安全」推进，下一步可做的是高密度轨迹扫描（沿关节空间曲线加密采样 + 自适应细分可疑区间）或局部运动包络界分析；即便加密扫描也只能降低漏检概率，不能替代严格连续碰撞证明，报告中必须区分措辞。
4. **另外两个不同拓扑角色的泛化验证（未做）**
   - 目前所有阈值、active 顶点数（20）、双峰区间（`0.046–0.223` 与 `0.75–0.94`）都是达妮卡左肘特定拓扑与绑定下的产物，换角色需重新检测区域、槽位与约束，不能照搬 129/133 骨号。
5. **旧长期记忆条目更新（等待用户确认）**
   - 记忆库中 `source=user` 的《达妮卡左肘局部权重修复试验结论》仍写「当前最佳 V5」，与现证据冲突（V5 非锚定盲评 0 胜 10 负 2 平被否；V6 盲评 2:6 负于 V5；回拉与 V5 近同；V8 在参考锚定盲评中获 4:0 非平方向性支持且数值 4532 与 Blender 363 全过、评审包已备）。
   - 遵守规则：`source=user` 记录不擅自 update/delete、不另建冲突副本。待用户明确回复确认后再改写。

---

## 10. 关键文件绝对路径索引

以下路径均为本机绝对路径（评审包内文件均已纳入 `SHA256SUMS.json`）：

- 本轮工作报告（本文件）：
  `<qoder_work>/danica_local_repair\WORK_REPORT_2026_12_23_V8_REFERENCE_BLIND_AND_PACKAGE.md`
- 原始只读 PMX（未改动）：
  `<user_local_pmx>/character.pmx`
- V8 验证摘要与总榜单：
  - `<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\verification_summary.json`
  - `<qoder_work>/danica_local_repair\experiment_leaderboard.json`
- 参考图 R 锚定盲评（V8 vs V5）：
  - 报告：`<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\review_reference_anchored_vs_v5\REFERENCE_ANCHORED_BLIND_REPORT.md`
  - JSON：`<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\review_reference_anchored_vs_v5\blind_review_results.json`
  - 映射与原文：`<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\review_reference_anchored_vs_v5\organizer_only\`
- 三方案盲评（原版 / V5 / 回拉，已更正口径）：
  - 报告：`<qoder_work>/danica_local_repair\results_pullback_probe\review_blind_three_way\THREE_WAY_BLIND_REVIEW_REPORT.md`
  - JSON：`<qoder_work>/danica_local_repair\results_pullback_probe\review_blind_three_way\blind_review_results.json`
  - 验证摘要：`<qoder_work>/danica_local_repair\results_pullback_probe\verification_summary.json`
- V8 建模师评审包：
  - 目录：`<qoder_work>/danica_local_repair\results_minimal_weight_v8_checkpointed\review_package\`
  - 入口说明：`...\review_package\MODELER_REVIEW_README.md`
  - 候选 PMX：`...\review_package\Danica_ElbowV8_Candidate.pmx`
  - 可交互对比 blend：`...\review_package\before_after.blend`
  - 签收模板：`...\review_package\modeler_review_signoff_template.csv`
  - 包哈希清单：`...\review_package\SHA256SUMS.json`
