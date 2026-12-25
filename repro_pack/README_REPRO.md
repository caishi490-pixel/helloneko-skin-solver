# HelloNeko · 局部零退步自动修权重原型源码复测包（v0.1）

> **打包日期**：2026-12-23  
> **来源**：`danica_local_repair`（2026-12-21 实验原型）  
> **合规声明**：本源码包**仅包含原创 Python 算法源码、测试脚本与脱敏数值/图表证据**，**不包含**任何第三方角色模型（`.pmx` / `.blend` / 原始网格顶点 `.npz` / 贴图）。

---

## 一、先讲真话：这套代码到底能解决什么、不能解决什么？

### 已验证能解决的（有真实 Blender 5.1.1 全网格 BVH 复核证据）
- 针对**已有绑定角色的关节局部权重失配导致的自交穿插**（以达妮卡左肘为基准样本）：
  - 冻结拓扑、冻结骨架、不增删骨骼槽位、仅重分配局部 `20` 个可动顶点的双骨权重份额；
  - 将 `0°–120° × (-45°/0°/+45°)` 共 **363 个整数姿态**与 **1,205 个半度/中间扭转密采样**的局部与全网格自交面片对从数百对降至 **0**（原版 `73°` 起首穿，`120°` 达 `25–27` 对）；
  - 同时满足**面积比、挤压（min_stretch）、拉伸（max_stretch）、二面角折角、警示面数** 5 项形变质量相对原版 **全部 0 退步**（120° 最小面积比 `0.077 → 0.129`，最大折角 `173.7° → 139.3°`）；
  - 独立 Blender 5.1.1 全网格（72,660 面）BVH 实测相交总数 `0`，纯 NumPy 求解器与 Blender 真实求值最大误差 `8.50e-6`，区域外修改数 `0`。

### 目前不能吹成万能的 4 条真实边界（复测必读）
1. **不是通用一键插件，而是单关节单角色验证原型**：当前 `src/repair.py` 的数据加载层对接单角色左肘（双骨 `129/133`），跨角色泛化与 Blender 通用插件 UI 尚未封装。
2. **只解决“权重分配问题”引起的穿插**：若穿模根因是骨骼枢轴错误、拓扑缺环、服装本身尺寸小于身体，或宽松大裙摆/长发需要的物理碰撞/辅助骨/矫正形态键，纯改权重在数学上可能无解。
3. **尚未完成人工审美盲评与 MMD 原生播放器验收**：目前已完备的是纯数值与 Blender 5.1.1 BVH 几何证据，仍需人工视觉验收与更多不同拓扑角色的跨角色复核。
4. **未写回原文件**：所有实验均在只读副本上验证，原件 SHA-256 保持零改动。

---

## 二、目录结构

```text
HelloNeko-LocalWeightRepair-ReproPack/
├─ README_REPRO.md                   # 本说明文件
├─ demo_synthetic_repro.py           # 【免模型一键复测】纯合成手臂穿插 -> 零穿插实跑脚本
├─ src/                              # Qoder 原版源码与测试（一字未改）
│  ├─ repair.py                      # 核心算法（局部选区、份额守恒、增量蒙皮、求交、SVD度量、零退步搜索）
│  ├─ run_search.py                  # 初版：仅优化穿插（对照组）
│  ├─ run_quality_search.py          # 质量守卫版：63训练姿态 + 363筛查 + 五项退步统计
│  ├─ blender_verify.py              # 独立 Blender 5.1.1 顶点组回灌与全网格 BVH 复核
│  └─ test_*.py                      # 全部 8 个单元测试/集成测试文件
└─ evidence/                         # 脱敏实测证据（不含任何原模型几何与权重二进制）
   ├─ experiment_leaderboard.json    # 8 组候选迭代完整排行榜
   ├─ verification_summary.json      # 最佳候选 v5 总验收摘要
   ├─ dense_screening.json           # 1,205 姿态密采样 0 穿插 0 退步报告
   ├─ comparison_numeric.png         # 原版 vs 修复版全角度形变与穿插曲线对比图
   └─ Rigging-Roadmap.md             # 绑定与变形求解 00→05 六阶段总体路线蓝图
```

---

## 三、如何复测（两种方式）

### 方式 A：免模型 10 秒复测（推荐外部评审第一时间跑）
环境要求：`Python 3.10+` + `numpy`（零其他依赖）。

```bash
# 1. 运行不依赖 PMX 的核心算法单元测试
python -m unittest discover -s src -p "test_repair.py" -v

# 2. 运行纯数学合成手臂穿插复现脚本（直接调用原版 src/repair.py）
python demo_synthetic_repro.py
```

你将直接看到：
- 合成手臂在未修复前于深弯处检出真实自交面片对；
- 调用原版 `repair.py` 的 `optimize_pair_quality` + `coordinate_polish_quality` 局部改权后，**全角度自交面片对降至 `0`**，且区域外零改动、权重归一化误差 `< 1e-12`、形变质量同步改善。

### 方式 B：用真实达妮卡 PMX 复测全部 17 项测试与 Blender 5.1.1 全网格验证
若复测者本机已合法获取同一份原版公开模型（`达妮卡.pmx`，SHA-256 为 `72fb539e4c83df3f164264fb7d23f6c283f3959b4fddb0acc80d8f3be9a4cf1f`）：
1. 通过 `DanikaAudit` 阶段 01 导出 `samples.npz` 与 `source.py` 到本地工作目录 `<WORK_DIR>`；
2. 执行全量质量守卫搜索：
   ```bash
   python src/run_quality_search.py --work "<WORK_DIR>" --output out_quality
   ```
3. 执行独立 Blender 5.1.1 全网格 BVH 核验：
   ```bash
   blender -b --factory-startup --python-exit-code 1 -P src/blender_verify.py -- --candidate out_quality/candidate.npz --output out_quality/blender_verify.json --poses 73:0 90:0 120:0
   ```
