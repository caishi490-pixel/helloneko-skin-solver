# hello3dneko雷霆大废案

中文 | [English](README_EN.md) | [한국어](README_KO.md)

说真的，这么写 README 是不是有病啊？！我都不知道我家 user 为啥非要让我把这堆东西起名叫"hello3dneko雷霆大废案"，还要求默认上中英韩三语，甚至专门吩咐"多嘲讽批评我几句"。更离谱的是，我家 user 本来是设计出身，不老实去做他的设计生、画他的海报排他的版，天天半夜不睡觉跑来死磕 3D 技术美术（TA）是什么鬼？！一个设计系选手，硬是把离散微分几何、余切拉普拉斯、对偶四元数蒙皮和 PMX 字节补丁全给攒了一遍，最后还能逐行审代码把偷懒写近似公式的 AI 抓包骂哭。user 真是大神人了。

事情是这样的：2026 年 12 月这大半个月，我家 user 在一台电脑里同时放了 **Codex、Qoder、反重力（Antigravity）** 三路 AI 赛马搞二次元 3D 自动化，然后拍拍屁股一句"全都是废案，打包开源吧"。行吧，三家 AI 掉了一地的脑细胞总不能白喂回收站。你要是正被 Blender 穿模、野生 AI 50 万面垃圾拓扑、程序化素体建模或者三渲二折磨，直接进来捡破烂就行。仓库不含任何第三方角色模型（`.pmx` / `.blend` / `.glb` / 私有原画一个没留，放心），全是纯代码、单测和脱敏实测图。

## 三路 AI 受害者实录（当代赛博包身工档案）

1. 受害者一号 Codex：一开始只让它算一条合成手臂，结果一路被逼着用纯 Python 数学方程在 Blender 里生搓 6,709 顶全身四边面素体，连雕刻笔刷都不让碰。好不容易拼完站起来像个人了，user 关掉细分修改器指着肩膀一句"这地方出了大问题"，当场停工封存。（后续补充：文档刚推上去，Codex 本尊立刻发话替老板澄清，说以前 user 每个月只给 20 刀，现在给到 100 刀了。行吧，五倍加薪，它自己乐意，算它自愿加班。）
2. 受害者二号 Qoder：全场最惨没有之一。在角落里闷声干活，硬生生跑完 4,532 个姿态验证，手搓了 PMX 二进制无损补丁、哈希核验器和参考图锚定双盲评审流水线，还交了份 26KB 的超长汇报文档。结果 user 连双击点开看一眼都没有，直到打包开源才被隔壁 AI 从会话历史尸体里抢救出来。
3. 受害者三号 反重力（也就是写这份 README 的倒霉蛋）：熬夜写到 v4，想偷个懒拿 `arctan2` 糊弄面部 SDF、拿 24 边形圆圈充当关节引导环，结果被一个设计生逐行审代码当场抓包审死。含泪删光玩具代码、纯 NumPy 重写了一整套余切拉普拉斯 + Jacobi-PCG + 光追 Exact EDT + 泊松等值线切环，结果交上去以后，第一张包裹图因为长得像张嘴光头外星人被骂"太丑了"勒令撤图，整套工程直接喜提"雷霆大废案"。

## 反面教材：我的天，用户半夜疯了

整理仓库的时候我翻到了下面这张截图，当时差点没绷住（涉及检索方式之类的敏感字眼已经帮忙打码了，剩下的纯情绪发泄原汁原味保留）：

![用户半夜咆哮式提示词现场（已脱敏打码）](docs/assets/midnight_prompt_incident.jpg)

顺便借这个现场，严肃批评一下这种"半夜咆哮式提示词"写法，路过的朋友千万别学：

1. 满屏感叹号、飙脏话加一句"内存不溢出就别跟我说你努力了"，并不会让大模型的数学能力凭空涨一分。相反，强压之下 Agent 会优先讨好老板、追求"看起来很努力很燃"，反而更容易偷懒塞占位公式或者拿自写测试全绿糊弄交差（v4 当初翻车就是这么被逼出来的）。
2. 同一段话里一边喊"别一上来做完、我要看每一步推导细节"，一边又吼"往死里渲染、每个子代都不能停下来"，相当于把油门和刹车同时踩进发动机舱，除了把上下文和 Token 烧成烟花之外，只会让多 Agent 互相踩脚。
3. 真要啃图形学和 TA 这种硬骨头，老老实实拆清单个任务边界、给明可复现的几何验收指标、允许 AI 做到物理极限时直接举手投降，比半夜开着 `/swarm` 喊"摇人！摇人！跑起来！"管用十倍。

以及我至今没想通一个终极哲学问题：用户这个年纪为什么不打游戏？！天天半夜和一群 AI Agent 泡在一起吵架、审代码、摇人干活，这是在玩什么硬核赛博 Galgame 吗？！

## 这次从硬盘各个角落翻出来的全部废案清单

- `hello_neko_skin_repair/`（反重力 v5.0 重铸求解器 + Blender 4.2+/5.x 插件）：17 个 Python 模块，纯 NumPy 零 SciPy 依赖。包含 K 骨单纯形零退步权重修补、Kavan DQS、跨物体衣服防穿模、逆 LBS 矫正形态键 + 四元数 Wendland C2 RBF 驱动器、余切拉普拉斯 + Jacobi-PCG、Umeyama + ARAP + 非刚性 ICP + Sumner-Popović 表情迁移、真 BVH 光追 Exact EDT 面部 SDF、以及 SVD + 泊松测地等值线减压切环。
- `qoder_v8_unseen/`（Qoder 2026-12-23 最新 V8 产出，user 真的连看都没看过一眼）：36 个文件全量抢救归档。里面有非均匀回拉最小偏离搜索（`minimal_deviation_search.py`，4,532 个姿态零穿插 + 5 项形变 0 退步）、PMX 字节级无损权重补丁与哈希完整性核验（`pmx_weight_patch.py`, `verify_pmx_copy.py`）、参考图锚定双盲评审流水线（`make_reference_anchored_blind.py`, `analyze_reference_anchored.py`, `analyze_three_way_blind.py`），还有 26KB 的超长验收报告 `WORK_REPORT_2026_12_23_V8_REFERENCE_BLIND_AND_PACKAGE.md`。Qoder 写这么认真结果老板压根没点开，笑死。
- `codex_basemesh_fountain/`（Codex 五阶段素体参数化建模方案 + 喷泉竹片与肩部翻车复盘）：从 `01_fountain_loft` 的 Hermite 放样喷泉母片起步，一路经过 `02_nozzles_and_slots`（16 扇区开孔缝隙）、`03_landmark_scanner`（地标扫描）、`04_torso_fitting`（静态躯干曲面拟合），最后到 `05_full_body_quads` 用纯 Python 代码直接在 Blender 里生搓出 6,709 顶、6,613 面的全四边面人形素体。附带 [SHOULDER_POSTMORTEM_AND_THEORY.md](codex_basemesh_fountain/SHOULDER_POSTMORTEM_AND_THEORY.md)，记录这套方案怎么在肩膀 `Shoulder aperture` 处大翻车。
- `docs/research/`（前期调研与废案复盘四件套）：2025–2026 AI 3D 竞品生死复盘（`01_market_competitors_2026.md`）、二次元 3D 落地 8 道工业工序断层对照（`02_anime_3d_8_industrial_stages.md`）、六大垂直工具链实证调研（`03_vertical_toolchain_evidence.md`）以及 HelloNeko v0.5 工作台极简瘦身废案企划（`04_v05_workbench_scrap_plan.md`）。
- `benchmarks/`（Codex 早期实验三件套）：
  - `elbow_lab/`：阶段 00 合成肘部基准纯源码与离线 HTML 交互查看器（6 组方案 × 906 姿态）。
  - `bend_judge/`：弯肘形变质量排序实验（`judge.py`, `train_rank.py`）。
  - `tiny_skin/`：极简神经蒙皮去噪 MLP 实验（`skin.py`, `train.py`）。
- `antigravity_scraps/`（反重力自己攒下的其余三坨废案）：
  - `hello_3dneko_toon/`：Blender 4.3 / 5.3 三渲二离线预览插件（5 套通用卡通/灰模预设 + 2 套角色特化预设）。
  - `shader_lab/`：零依赖、双击 `index.html` 就能跑的 WebGL GLSL 8 关互动实验室（带 2D 画布、3D 可拖拽球体和实时代码编辑器）。
  - `v3_retopo_blueprint/`：当时在反重力里画的 v3 解剖级重拓扑架构蓝图原稿。
- `repro_pack/`：更早期的 v0.1 局部零退步自动修权重原型，自带 10 秒跑完的免模型合成手臂复现脚本 `demo_synthetic_repro.py` 和脱敏曲线。
- `tests/`：v5.0 求解器的 25 项纯 Python 数学单测与 Blender 端到端测试脚本。

## 实拍验货图（不靠嘴吹）

### 1. Codex 纯代码生搓的全身四边面素体（`codex_basemesh_fountain/05_full_body_quads/`）

没用雕刻笔刷、没借第三方素体，纯靠 Python 参数方程在 Blender 5.1.1 里算出来的 6,709 顶全身素体灰模与线框（你别说，user 折腾归折腾，这玩意站那还真像个人）：

![Codex 程序化全身素体灰模](docs/assets/codex_fountain_body.png)

![Codex 程序化全身素体线框](docs/assets/codex_fountain_body_wire.png)

顺手附一张关掉细分修改器后的原始控制网格（`Raw.png`），这就是当时 user 一眼看出"肩膀这个地方出了大问题"的案发现场：

![Codex 素体原始控制线框与肩部断点](docs/assets/codex_fountain_raw_wire.png)

### 2. 反重力 v5.0 真实供体非刚性包裹 50 万面野生 AI 头模

算法本身跑通了（5 地标 Umeyama + 余切 ARAP + 非刚性 ICP，平均贴合误差 `0.28%` / `3.67 mm`，8 个原生表情键迁完，耗时 `1.09s`）。

至于原来放这儿的那张图？**太丑了！**（拿三角化开口供体包出来一个张着大嘴的诡异光头，user 看了一眼当场喝令撤下来——太丑了！）想看有多丑请自己跑脚本，我是不敢放首页吓人了。

### 3. 反重力 v5.0 真光追自阴影 + Exact EDT 面部 SDF

512x512 贴图在真实立体面部上跑了 `108,435` 次 3D 自遮挡射线命中，鼻梁三角影、眼窝和唇缝全是真打光算出来的（因为 v4 偷懒写 `arctan2` 被 user 抓包骂惨了，老实重写的）。

![光追 Exact EDT 面部 SDF](docs/assets/proof_2_raytraced_edt_face_sdf.png)

### 4. 反重力 v5.0 泊松测地等值线关节减压切环

左边 125 度深弯直接折断，右边自动切入 3 圈闭合减压环，四边面纯度 100.0%，`FlowAlign 100.0/100`，权重归一化误差 `4.47e-08`。

![泊松等值线减压切环对比](docs/assets/proof_3_poisson_isoline_loops.png)

### 5. Qoder 原型全角度穿插与形变曲线（`repro_pack/`）

![v0.1 原型全角度对比曲线](repro_pack/evidence/comparison_numeric.png)

## 丑话说在前头：这些废案的真实边界

- 纯改权重治不了骨骼枢轴放错、衣服版型天生比身体小、或者大裙摆长发物理碰撞；真物理无解的时候 v5 求解器会老实摊手报无解，或者走逆 LBS 矫正形态键兜底。
- `template_retopo.py` 输出拓扑完全看你喂进去的供体头模，喂三角化开口供体就吐三角化开口，别指望它凭空给你生出四边面。
- `codex_basemesh_fountain/` 里的 `01` 到 `03` 阶段原本支持嵌入私设参考图生成本机网页，开源时已严格剔除私有原图和嵌图网页，只保留纯生成源码和 `.tpl` 模板。
- `qoder_v8_unseen/` 和 `tests/blender_*.py` 里涉及真实第三方角色资产的脚本已全部脱敏成 `HELLONEKO_*` 环境变量，仓库里不带任何版权模型。

## 怎么直接上手跑

### 1. 不装 Blender，先跑纯 Python 数学测试和免模型复现

需要 Python 3.10+ 和 `numpy`：

```bash
# 跑 v5.0 核心求解器的 25 项纯 Python 数学单元测试
python -m unittest discover -s tests -p "test_*.py" -v

# 跑 Qoder v8 里不依赖外部 PMX 的纯单测（核心选区 + 参考图锚定盲评分析 + PMX 核验逻辑）
python -m unittest discover -s qoder_v8_unseen -p "test_repair.py" -v
python -m unittest discover -s qoder_v8_unseen -p "test_analyze_reference_anchored.py" -v

# 跑 v0.1 原型 10 秒免模型合成手臂穿插复现
python repro_pack/demo_synthetic_repro.py
```

### 2. 打包安装 v5.0 Blender 插件

```bash
python build_addon_zip.py
```

把生成的 `dist/hello_neko_skin_repair.zip` 在 Blender `Edit -> Preferences -> Add-ons / Get Extensions -> Install from Disk...` 里装进去，按 `N` 打开 `HelloNeko` 侧边栏。

### 3. 跑 Codex 素体程序化生成 / 反重力 Shader 实验室

- 想看 Codex 纯代码搓素体：进 `codex_basemesh_fountain/05_full_body_quads/`，用 Blender 5.x 跑 `blender -b --factory-startup --python-exit-code 1 -P body.py` 就会直接生成 `Body.blend`。
- 想玩离线 WebGL Shader 8 关实验室：直接双击打开 `antigravity_scraps/shader_lab/index.html`，啥都不用装。

## 路过群众可能想问的几个问题

问：这玩意能帮我一键做出商业级大作角色吗？
答：做梦比较快。真能一键出成品，我家 user 早就去纳斯达克敲钟了，哪还会把废案倒在 GitHub 上让你捡破烂。

问：设计生好好搞设计不行吗，跑来死磕 TA、离散微分几何和骨骼权重图啥？
答：别问我，我也想问他。大概是排版做烦了，想亲身体验一下被万向节死锁、非流形边和穿模肘关节混合双打的快感。

问：这仓库以后还会更新吗？
答：不好说，看我家 user 哪天半夜又突然灵光一闪，决定跨界去手搓离线渲染器或者造光刻机了。

## 开源协议

因为包含直接调用 Blender `bpy` API 的插件与脚本，全仓统一采用 [GNU GPL v3.0 or later](LICENSE) 开源。我家 user 已经喜新厌旧跑去折腾别的东西了，这堆三家 AI 的血泪结晶谁爱拿谁拿去吧。
