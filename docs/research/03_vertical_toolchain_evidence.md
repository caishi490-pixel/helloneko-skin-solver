# 二次元 3D 角色垂直专业工具链与 AI 3D 竞品实证调研（v2 · 修订版）

> **修订说明**：本版纠正初版仅对比通用 AI 生成器与 Blender MCP 的狭窄视野，补全着色、换装、权重、物理、资产质检、角色制作 **6 大垂直专业生态** 的联网实证调研；撤回所有未经对照实验验证的主观评分（如“几乎 0 分”“70% 手工”“全网空白区”）；修正八道工序串行工作量与并行日历周期的口径差异。

---

## 一、六大垂直专业工具链实证调研（带出处）

### 1. 二次元着色与法线编辑方向
* **lilToon**（`https://github.com/lilxyzw/lilToon`）：MIT 免费开源，Unity/VRChat 主流二次元着色器。支持 3 层阴影、MatCap、轮廓光、反转法线描边（支持贴图/顶点色遮罩）、毛绒、折射、AudioLink，并**内置 SDF 阴影模式**与自动裁剪未用特性的编译优化。
* **Poiyomi Toon / Pro**（`https://github.com/poiyomi/PoiyomiToonShader`、`https://poiyomi.com`）：基础版 MIT 免费，Pro 为 Patreon 订阅（\$10+/月）。支持多套着色范式、最多 4 个 Decal 与 4 个 MatCap、**内置对标《原神》《绝区零》风格的 SDF 阴影模式**及反转法线描边。局限在于界面庞大、学习成本高，且 SDF 模式高度依赖与模型拓扑匹配的专用数据贴图。
* **UnityChan Toon Shader（UTS2 / UTS3）**（`https://github.com/unity3d-jp/UnityChanToonShaderVer2_Project` / Unity Package Manager）：免费开源，面向动画与游戏管线。采用 3 层明暗色与 **Shading Grade Map / Position Map** 控制固定阴影与面部光影，配反转法线描边。局限在于版本历史碎片化，在部分现代管线（如 Forward+）下需手动排错。
* **Blender 侧 NPR 工具**：**Abnormal**（`https://github.com/bnpr/Abnormal`，开源顶点法线编辑插件，专门解决二次元面部与头发默认法线脏影）、**Goo Engine**（面向 NPR 动画的 Blender 社区分支）、**Malt**（Blender 专用 NPR 渲染管线）。
* **实证边界**：行业**绝不缺高质量二次元着色器**。真正缺失的是**上游自动生产输入数据的环节**——AI 3D 工具（Tripo/Meshy/混元）输出的是通用 PBR 贴图与默认平滑法线，缺少与拓扑对齐的 Face SDF 阴影图、ILM 通道、顶点色描边权重与自定义面部法线。

### 2. 换装与跨素体适配方向
* **Modular Avatar**（`https://github.com/bdunderscore/modular-avatar`，文档 `https://modular-avatar.nadena.dev/`）：免费开源，Unity/VRChat 非破坏性装扮框架，通过 `Merge Armature`、`Blendshape Sync`、`Bone Proxy` 在构建时自动合骨与同步体型滑块。
* **VRCFury**（`https://github.com/VRCFury/VRCFury`，文档 `https://vrcfury.com/`）：免费开源，提供 `Armature Link`、`Blendshape Link` 与上传期 `Blendshape Optimizer`。
* **Avatar Optimizer（AAO）与 d4rkAvatarOptimizer**（`https://github.com/anatawa12/AvatarOptimizer`、`https://github.com/d4rkc0d3r/d4rkAvatarOptimizer`）：免费开源，通过 `Remove Mesh By Blendshape` 自动剔除被衣物遮盖的素体三角面以防穿模，并合并材质与骨骼优化性能。
* **Mochi Fitter（もちふぃった～）**（Booth 商业工具，社区适配表 `https://github.com/eringiriri/mochifitter_list`）：基于 **RBF（径向基函数）变形场**，将原本为素体 A（如 Manuka、Kikyo、Shinano）制作的服装网格自动变形并重算权重，跨素体穿到素体 B 上，再交由 Modular Avatar / VRCFury 非破坏性装配。
* **实证边界**：Modular Avatar / VRCFury 要求服装本身已带匹配骨架与 Blendshape；Mochi Fitter 依赖**源素体→目标素体的预制转换 Profile** 且假设输入为干净分件的商品服装。面对 **AI 刚生成的、无骨架、无源素体 Profile、带粘连的野生服装网格**，上述工具无法直接一键适配。

### 3. 权重传递与蒙皮方向
* **Blender 原生 `Data Transfer` 修改器**：免费内置。直接把素体权重投影复制到衣服上，在紧身衣上效果好，但在宽松/蓬松的二次元大裙摆与大袖子上容易强行贴合身体轮廓导致严重形变拉扯。
* **Robust Weight Transfer**（`https://github.com/sentfromspacevr/robust-weight-transfer`）：免费开源 Blender 插件，基于 SIGGRAPH Asia 2023 论文 *Robust Skin Weights Transfer via Weight Inpainting*，大幅改善腋下、胯部、胸口等高曲率区域的脏权重，已成 VRChat/Blender 换装常用工具。
* **Voxel Heat Diffuse Skinning**（Superhive / Blender Market 商业插件，约 \$50）：通过体素网格计算骨骼热扩散，可绕过 Blender 原生 `Bone Heat Weighting: Failed` 报错，直接对非流形、多层重叠衣物蒙皮，新版带 *Auto Fusion Skinning*。
* **实证边界**：公开测评（CGDive、Blender Artists）明确指出，Voxel Heat 等线性蒙皮仍存在 **Cross-Mesh Bleeding（窄裙/大腿内侧权重串色）** 问题，且把宽裙摆当弹性橡胶而非真实布料，大动作时仍会发生穿透或塌陷，必须结合局部修权重、修正形态键或物理模拟。

### 4. 二次元头发与服装物理方向
* **Magica Cloth 2**（Unity Asset Store，约 \$35，官网 `https://magicasoft.jp/`）：基于 Unity DOTS/Burst 的 PBD 布料与骨骼模拟，支持 `MeshCloth` 真实褶皱、点/边碰撞、自碰撞与 Backstop 防穿模。局限：需在 Unity 手动配置复杂碰撞体，且不被 VRChat 上传审核允许，也无法原生写入通用 `.vrm` 规范。
* **VRChat PhysBones**（免费内置于 VRChat SDK）：针对多人网络同步与抓取交互高度优化的弹簧骨系统，支持球/胶囊碰撞体；但锁死在 VRChat 生态且不支持网格间布料碰撞。
* **VRM SpringBone**（免费开源 VRM 标准，经 UniVRM 或 Blender VRM 插件配置）：跨 VTuber 软件通用（VSeeFace、Warudo 等）；主要依赖基础球/胶囊碰撞体，不支持网格级碰撞，极端动作下仍容易穿模。

### 5. 资产质检与验证方向
* **VRChat SDK Validation & Performance Ranks**（`https://creators.vrchat.com/`）：上传前自动检查面数、材质槽数、骨骼/PhysBone 数量、Descriptor 缺失与违规组件，并提供有限的 `Auto Fix`。
* **UniVRM Validator**：导出/导入 VRM 时校验骨骼映射、BlendShape 代理、材质兼容性与元数据。
* **实证边界**：VRChat SDK 的 `Auto Fix` 只能补默认组件或剥离禁止脚本；**无法自动将 UniVRM 复杂材质无损映射为高性能着色器、无法自动将 `VRMSpringBone` 转为 `VRC PhysBones`、无法自动映射 Viseme 口型**，也不负责上游建模阶段的网格非流形、坏法线、静态/动态几何穿模修复。

### 6. 角色制作与通用绑定方向
* **Reallusion Character Creator（CC5 / CC5.2）**（`https://www.reallusion.com/character-creator/`，约 \$8–\$16/月或买断 + AI Points）：已推出 **`CC Wrap`**，可将外部静态 AI 生成网格包裹重拓扑为标准 CC 拓扑，直接接入动作库、面部动捕（AccuFACE）与服装系统。局限：强绑定 CC 商业生态与付费点券，且对极端夸张的日系二次元比例（超大眼、特殊头身比）仍需人工修权重。
* **Auto-Rig Pro**（Superhive / Blender Market，Lite \$25 / Full \$50）：Blender 绑定事实标准，提供 `Smart` 自动定骨、`Remap` 动作重定向、Bendy-Bones 变形与 Unity/UE/Godot 导出。
* **上游 AI 生成与 Blender Agent 生态（摘要）**：
  * **Tripo Studio**（Pro \$20/月起，已含部件拆分、Smart Mesh P2.0 四边面、多物种自动绑骨，每步耗积分）；
  * **腾讯混元 3D Studio**（开源权重 + 云工作台，`Hunyuan3D-Part` 50+ 组件拆分 + `PolyGen` 智能拓扑 + 4K/8K 贴图）；
  * **Meshy**（Pro ~\$20–28+/月，Agent 流程与 PBR 强，但 Reddit 集中吐槽 Blender Bridge 锁付费墙与月积分过期清零）；
  * **3D-Agent**（\$14–\$99/月无免费版，直接运行于 Blender 视口）与开源 **`halilogia/Blender-Copilot`**、**`harveyxiacn/blender-mcp-ai`**（均已实现多视角截屏视觉闭环、原子撤销或 Checkpoint 快照）。

---

## 二、工期口径修正说明（澄清初版 22–35 天 vs 2–4 周的差异）

初版文档中八道工序各自标注的估算相加为 **22–35 人天**（1–2 + 3–5 + 3–5 + 1–2 + 3–5 + 4–7 + 3–5 + 3–5），与开头“2–4 周”存在口径未对齐：
* **单人全栈串行制作**（同一位美术兼做建模、UV、贴图、绑定、权重、引擎进场）：按上述估算累加约为 **22–35 个工作日（约 4.5–7 周）**，具体随角色服饰复杂度与返工轮次浮动；
* **商业游戏团队流水线并行**（原画/模型师/绑定师/TA 分工交错，例如模型拓扑定稿后贴图绘制与骨骼/表情搭建可同步推进，且复用项目既定素体与 Shader 模板）：压缩后日历交付周期通常在 **2–4 周**。

---

## 三、扣除已被成熟工具占领的领地后，真正值得验证的 3 个硬核切口

在完整纳入上述 6 大垂直生态后，不能再声称存在“全网 0 分空白区”。成熟引擎侧的着色器（lilToon/Poiyomi）、商品换装装配（Modular Avatar/VRCFury/Mochi Fitter）、通用权重传递（Robust Weight Transfer/Voxel Heat）、物理模拟（Magica Cloth 2/PhysBones）与上传校验（VRChat SDK）都已非常强大。

**真正尚未被打通的断层，集中在“上游野生 AI 粗模（无骨架、无标准素体 Profile、无分层、无二次元渲染数据通道）”进入“下游成熟垂直生态”之间的自动化桥接**：

1. **二次元专用着色数据自动化**（不是重造一个 lilToon，而是为野生 AI 角色自动生成可用的面部平滑法线、Face SDF / 阴影遮罩、基础顶点色描边权重与干净重投贴图）；
2. **跨素体野生 AI 服装适配与动态防穿模**（弥补 Mochi Fitter 依赖已知源素体 Profile、Voxel Heat/Data Transfer 在宽松二次元裙摆上串色穿模的断层）；
3. **可执行的资产质量检测与修复闭环**（在进入 VRChat SDK / Unity 之前，在 Blender 侧自动检出并尝试修复拓扑、UV、法线、权重归一化与动作穿模，输出可复现的数值与视觉证据）。

> **下一步的唯一检验标准**：不再停留在文档和口头判断，而是对现有 HelloNeko 仓库代码做严格源码审计，并用真实复杂 AI 生成角色跑通可重复的对照实验（对比原生 Data Transfer / Robust Weight Transfer / 直接导入的量化指标与实拍图），用实验证据验证这三项能力是否真的成立。
