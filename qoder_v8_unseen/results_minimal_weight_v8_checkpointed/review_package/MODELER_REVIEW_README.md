# 达妮卡左肘局部权重修复 V8 — 建模师评审包说明

> **本包用途**：交给建模师/人工评审做最终外观与穿插取舍判断。它不是阶段 02 的完成交付证明。
> **未完成的验收**：① 建模师/人工结合无红标外观与穿插证据签字认可；② 原生 MMD 运行时验证（本机无 MikuMikuDance / PMX Editor / nanoem，未做）；③ 连续运动安全证明（现有结论均基于离散整数/半度网格与随机采样）；④ 另外两个不同拓扑角色验证。
> **AI 盲评结论不能替代上述任何一项。**

## 1. 候选 V8 是什么、改了什么

- 候选名：`minimal_weight_deviation_v8`（在 96 个姿态上从 V5 出发做坐标+随机搜索，硬约束为零局部相交与五类质量相对原版退步为 0，目标为最小化相对原版权重份额偏离 `penalty`、区域几何位移 `geometry_cost` 与轻度折角代价 `fold_cost`）。
- 只重分配 **骨 129（左腕捩）与骨 133（左ひじ）** 在局部修复区 24 个顶点中的 20 个 active 顶点上的份额；其余 4 个非 active 点（13718、13759、13788、13789）未变。
- 区域外所有顶点、所有非 129/133 槽位权重逐元素等于原版；全部权重非负、每行和为 1（误差 < 2e-6，Blender 顶点组实测误差 ≤ 2.88e-8）。
- 相对原版共改变 **20 个顶点**的 129/133 份额（相对 V5 改变 18 个 active 顶点的份额）。

## 2. 已跑过的硬验证（全部为本机新跑出的证据）

| 验证项 | 结果 | 证据文件 |
|---|---|---|
| 独立数值筛查（4 组共 **4532** 个姿态：整数 363 + 半度密排 1205 + 偏轴独立 964 + 新种子 20261227 随机 2000） | 候选局部相交 **0**（原版大量相交），五类质量退步 **0**，结构退步 **0**，四组全部 `passed_numeric_gate=True` | `numeric_gate_summary.csv`、`../independent_validation/` |
| Blender 5.1.1 全网格 363 整数姿态 | 全网格相交面对总数 **0**（原版 **2405**），局部相交 **0**，与原位 LBS 数值最大误差 `8.50e-6`；status 为 `210 no_flag / 135 review / 18 area / 0 collision`，逐案比原版更差 `worse_status_than_original = 0` | `regression_blender_363.csv`、`../independent_validation/blender_full_363.json` |
| 18 个 area 标签的来源 | 全部是原版处于 `collision` 时被碰撞标签掩盖的 `rel_area<0.10` 状态在碰撞消除后“解掩”；这 18 案 V8 的 `min_area` 全部**高于**原版，面积指标退步为 **0** | `regression_blender_363.csv`（筛选 `v8_status == area`） |
| 独立 PMX 解析器（`mmd_tools.core.pmx` 按文件路径直载、绕开包级 `bpy` 导入、不捕获 `struct.error`） | 原文件与副本均完整消费字节流；9 类元素计数全等；全部面一致；顶点坐标差 `0.0`；四列骨索引完全一致；变化顶点恰为 20 个 active 顶点；权重非负归一 | `pmx_cross_parser_check.json` |
| PMX 层回滚 | 把原始权重打回 V8 副本后，生成文件与磁盘原 PMX **逐字节一致**，SHA256 同为 `72fb539e4c83df3f164264fb7d23f6c283f3959b4fddb0acc80d8f3be9a4cf1f` | `rollback_check/rollback_byte_identity.json` |
| `.blend` 骨架/修改器/回滚实测（在**全新 Blender 进程从磁盘打开**后验证） | 真骨架 `达妮卡_arm` + Armature 修改器 `mmd_armature` + 原顶点组均在；关闭 Armature 修改器网格精确回静止坐标（差 `0.0`）；内嵌回滚脚本把 129/133 权重在**全部 63270 个顶点**上恢复到与原版误差 **`0.0`**（幂等二跑仍 `0.0`），4 个测试姿态下形变网格与原版 LBS 误差 `4.2e-6–7.2e-6`；再切回 V8 形变往返差 **`0.0`**；`POSE_PRESETS.py` 实测可用 | `blend_rollback_verification.json`、`blend_build_report.json` |
| 原始 PMX 未被修改 | 全流程前后磁盘 SHA256 均为 `72fb539e4c83df3f164264fb7d23f6c283f3959b4fddb0acc80d8f3be9a4cf1f` | 上述各报告及 `package_build_manifest.json` |

注意 V8 在 363 个整数姿态中仍有 **294** 个姿态的 `angle_p95`（折角 95 分位）高于原版（V5 为 310 个）：`fold_cost` 下降是相对超出量的下降，不等于折角分布已与原版完全重合。

## 3. 视觉盲评结论（AI 评审，仅供建模师参考）

### A. 参考图 R 锚定保真度盲评（V8 vs V5，“谁更像原版权重 R”）
- 8 个姿态，每图三行 `R`（上，原版权重）、`X`/`Y`（匿名，逐案随机 4:4），所有行共用 R 的固定相机与缩放；两名独立评审均只 Read 指定 8 张图各一次（`tool_uses=8`，符合预期；完整工具目标未独立审计）。
- **逐案解码回真实身份后**（X/Y 跨案含义不同，绝不能按字母汇总）：
  - 评审 1：V8 2 票 / V5 0 票 / 平 6（两票均为 low confidence，故 medium/high 档 `n=0`，**不是 6 平**）。
  - 评审 2：V8 2 票 / V5 0 票 / 平 6（Case 2 `120,+45` 为 medium，Case 3 `120,-45` 为 low；medium/high 档 `n=4` 为 V8 1、V5 0、平 3）。
  - 两人合计 16 票：**V8 4 票、V5 0 票、平 12**；medium/high 合计 `n=4`：**V8 1、V5 0、平 3**；两人从未在一案上投出对立候选（V8 vs V5 对立为 0）。
- 几何对照：V8 在全部 8 案相对 R 的区域顶点 RMS 位移都比 V5 小约 **17.3%**，方向与保真度投票一致。
- **但两人都指出共同局限**：V5 和 V8 相对 R 有共同的系统性外观偏差（内角小凸唇/前缘微凹、折槽明暗与宽窄形态不同于 R），且共同偏差大于 V8 与 V5 之间的差别；12/16 为平局，优势温和且多数为低信心。

### B. 非锚定三方案盲评（原版 / V5 / 回拉 t=0.93，“哪种折痕更自然”）
- 结论：**AI 评审对“什么叫自然褶皱”审美相反，不能多数投票假装客观**。
  - 评审 1 偏好浅、顺、平滑的折面：原版对 V5 6:0、对回拉 6:0（喜欢原版不代表原版权重可交付——原版在 Blender 363 上有 2405 对相交和 144 个 collision 状态，灰模图不显示内部穿插）。
  - 评审 2 偏好保留窄 V 槽、小凸唇与尖收口：V5 对原版 5:1、回拉对原版 5:1（把过度平滑称为“折痕被桥接抹平、收口圆钝”）。
  - 回拉 t=0.93 与 V5 几乎分不开：评审 1 给 0/1/5（唯一非平为 low），评审 2 给 1/0/5（唯一非平为 medium），两人各 5/6 平局。因此回拉不是相对 V5 的已证实视觉升级。
  - 口径更正记录：早期口头/手写文字曾把“评审 1 的 medium/high 档”误写成 6 平；实际评审 1 的 6 组 `v5_vs_pullback` 全是 low confidence，medium/high 子集为 `n=0`。现已在三份报告/JSON 中全部更正。

## 4. 文件清单与怎么用

1. **交互对比首选**：`before_after.blend`（Blender 5.1.1 生成，模型 `达妮卡_mesh`、骨架 `达妮卡_arm`）
   - 打开默认是 **V8 权重、rest pose**。
   - Text Editor 里选 `ROLLBACK_to_original.py` 点 Run Script → 切到**原版权重**。
   - 选 `APPLY_V8_candidate.py` 点 Run Script → 切回 **V8 权重**。
   - 摆测试姿态：Scene Properties → Custom Properties 改 `pose_flex` 与 `pose_twist`，然后运行 `POSE_PRESETS.py`（例如 `120` / `45`）。
   - 所有 pose bone constraints 与 IK 已 mute（保证纯 LBS 对比不被辅助骨自动补偿干扰）；骨骼、层级、顶点组、Armature 修改器均真实保留。详见文件内 `README_建模师必读.txt`。

2. **PMX 独立副本**：`Danica_ElbowV8_Candidate.pmx`（SHA256 `e2c4794093f583bd47ef75bfc63dc517ee783408923b7a2880e295b838ae5044`）
   - 由 `pmx_weight_patch.py` 在原件字节副本上只改写权重浮点字节生成，全文件仅 **78 字节**变化，从未覆盖原文件。
   - 可用于建模师自己的 MMD/PMX Editor 环境做原生验证；**不要公开配布或商用**。

3. **权重改动清单**：
   - `weights.diff`：全部 63270 顶点槽位表的 unified diff，只含变化的 20 个顶点。
   - `weights_region_slots.csv`：24 个区域顶点 × 4 槽位的完整对照（含骨号、骨名、前后权重、`fraction_133`、是否 129/133 槽位、是否变化）。

4. **回归表**：
   - `regression_blender_363.csv`：363 个整数姿态的 Original vs V8 全网格/局部相交对数、`status`、`min_area`、拉伸、`max_angle_change`、`marked` 及逐项差值。
   - `numeric_gate_summary.csv`：4532 个数值姿态分 4 组的门槛与退步汇总。

5. **评审图（`visual_review/`）**：
   - `clean_grey_no_red/`：5 个代表姿态的无红标灰模自然度图（Original/V5/V8 同机位并排、明标身份，供审美判断）。
   - `collision_evidence_red_faces/`：同样 5 个姿态、**完全同一机位**的穿插证据图，把局部相交面对涉及的面标红（例如 `120,+45` 原版 25 对相交、26 个红面；V5 与 V8 均 0 对）。建议与无红标图成对翻看。
   - `reference_anchored_blind_images_v8_vs_v5/` 与 `three_way_blind_images_original_v5_pullback/`：两轮 AI 盲评用过的原图副本与对应报告。

6. **人工签收记录**：`modeler_review_signoff_template.csv` — 请建模师逐姿态填写自然度是否可接受、褶皱风格偏好、缺陷描述、是否已核对碰撞证据与签名日期。未填满前不得视为人工验收通过。

## 5. 许可与回滚检查副件说明
- 模型仅供本地评审，禁止二次配布、拆件改造其他模型或商用。
- `rollback_check/RolledBack_PMX_byte_identical_to_original.pmx` 是用于证明“回滚到字节级原版”的本地校验产物（内容与原 PMX 完全相同），**对外转交评审包前可删除该文件**（删除不影响任何结论，`rollback_byte_identity.json` 已记录其 SHA256）。
- `SHA256SUMS.json` 记录包内所有文件的 SHA256 供完整性核对。
