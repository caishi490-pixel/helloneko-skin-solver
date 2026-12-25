# HelloNeko v0.5 战略级产品落地方案：工作台极简瘦身 × 可执行可视化配方记忆 × 术语库自动门禁

> **编制角色**：`intel-hunter`（全网实战情报与技术壁垒重构师）  
> **现状基线**：基于 Hello 3DNeko v0.41 真实代码库（`run_pipeline.py studio` + `neko_sandbox/` + `docs/GRAPHICS_AND_3D_GLOSSARY.md`）与本次《Hello World 星光猫娘》电影级绝世难题复原全链路实证。  
> **核心目标**：刀刃向内、直面社区最尖锐的三大质疑——**①“工作台多余”②“牛奶盒用普通 MCP 也能跑”③“记忆跟 SKILL.md 重叠”**——把 HelloNeko 从“功能堆叠的极客实验品”重塑为**全网不可替代的 AI 3D 电影级资产生产与质检工作台**。

---

## 一、刀刃向内：为什么 v0.41 会招致三大质疑？（根因诊断）

通过对仓库源码（`README.md`、`neko_sandbox/README.md`、`RELEASE_v0.4.0.md`）与外部竞品（`ahujasid/blender-mcp`、`blender-skills`、Qoder IDE + MCP、`3D-Agent`）的客观对标，社区质疑并非空穴来风，而是精准戳中了 v0.41 的三个结构性断层：

| 社区尖锐质疑 | v0.41 真实存在的暴露面 | 为什么在 IDE + MCP 面前显得“不够硬” | v0.5 破局总纲 |
| :--- | :--- | :--- | :--- |
| **质疑 1：工作台多余** | `studio` 与 `neko_sandbox` 分裂成两个独立服务端口；`neko_sandbox` 甚至关闭了 Blender 渲染入口；侧边栏塞满分支/金库/工单/习惯计票/社交私聊等重管理概念，首次打开却看不到“普通 MCP 绝对给不了的 3D 视觉超能力”。 | 如果工作台只是“GLB 查看器 + 表单管理器”，用户宁愿在 Cursor/Qoder/Claude Code 里直接开 Blender 窗口看。 | **双核合一 + 极简瘦身**：把工作台砍到只剩 **3 个 IDE 永远做不到的硬核视觉面板**（空间锚点与线框视口、A/B 实时渲染对比与图钉标注、红绿灯图形学门禁仪表盘）。 |
| **质疑 2：牛奶盒用普通 MCP 也能跑** | v0.3 首页实机成品聚焦完达山牛奶盒与红富士苹果（单一封闭壳体 + 平面 UV），复杂二次元角色归档在历史文档中。 | 规则低模物体掩盖了 HelloNeko 在**多部件解耦（MMU）、私有高精资产库复用、Cycles 混合渲染、单灯 Pass 物理验证**上的降维优势。 | **以《Hello World 星光猫娘》作为 v0.5 官方基准靶场（Flagship Benchmark）**，内置一键复现/拆解该 8 子系统电影级场景的工程流与单灯 Pass 检验器。 |
| **质疑 3：记忆跟 `SKILL.md` 重叠** | v0.41 四层记忆主要以纯文本条目存在 SQLite 中，最终打包成 JSON 文本（`neko_task_pack`）喂给 Agent；可执行的“试做”仅支持单根程序化教学发束的 1 个滑块（分叉起点 20%~89%）。 | “把文字规则按条件拼进 Prompt”在外人眼里就是“动态版 `SKILL.md`”，没有体现出不可替代的图形学执行力。 | **升级为“可执行可视化配方记忆（Executable Visual Recipe Memory）”**：每条记忆绑定**真实可跑的 Blender 5.x 节点/修改器配方 + 渲染对比缩略图 + 量化门禁指标**，一键对任意部件生效并出 A/B 分屏渲染！ |

---

## 二、支柱一：HelloNeko v0.5 工作台极简瘦身方案（Radical Simplification）

**核心设计原则**：**删掉一切“聊天框就能干的管理表单”，把 90% 像素面积留给“IDE 聊天框永远干不了的空间视觉真相源”。**

### 2.1 架构瘦身：双入口合并为单进程工作台
* **合并 `studio` 与 `neko_sandbox`**：废除用户需要记住两套启动命令（`run_pipeline.py studio` vs `python -m neko_sandbox.server`）的割裂设计，统一为单一命令 `hello-neko --open`（默认绑定单一端口 `127.0.0.1:18766`），把“无头 Blender 5.x OptiX 渲染面”作为可选热插拔 Worker 接入同一工作台（无 Blender 时优雅降级为 WebGL2 纯预览模式，有 Blender 5.x 时立刻解锁实时 OptiX 对比与门禁质检）。
* **默认折叠非核心模块**：将在线社区私聊、账号面板、版本分支树、数据库冷备份等低频功能收进右上角 `⚙ Settings / Vault` 抽屉；首次打开零弹窗、零概念轰炸。

### 2.2 极简三栏视口布局（为什么它绝对不是“多余的壳”）

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ [HelloNeko v0.5]  场景: HelloWorld_Neko  |  [OptiX 5070Ti 就绪]  |  ⚙ Vault  │
├──────────────────┬──────────────────────────────────────┬────────────────────┤
│ 左栏：MMU 部件树  │        中央主视口（核心壁垒区）        │ 右栏：门禁 & 配方  │
│ (最小建模单元)    │                                      │                    │
│ ▸ Stage_Cube     │  [WebGL2 线框/拓扑] [OptiX A/B 分屏]  │ 🚦 术语门禁 (8/10) │
│ ▸ HelloWorld_Arc │  [单灯 Pass 逐层滑块: P1→P5]           │ ❌ D7 薄纱黑斑风险 │
│ ▸ Char_Face      │                                      │    → [一键套配方]  │
│ ▸ Char_Hair_Ears │   (支持 3D 视口直接打图钉 + 画线标注    │ ✅ D4 SSS 暖影通过 │
│ ▸ Cloak_Fur      │    自动写入世界坐标 XYZ 到返工单！)    │ ✅ D9 AgX/Glare    │
│ ▸ Tulle_Skirt    │                                      │ ────────────────── │
│ ▸ Tail_Bells     │                                      │ 🧪 命中配方记忆(3) │
│                  │                                      │  [图] 暖桃SSS皮肤  │
│ [+锚点契约检查]   │  [底栏：10 视图快切 / 误差热力图]     │  [图] 4层薄纱防黑  │
│ 脚底Z=0.480±0mm  │                                      │  [图] 刘海彩透影   │
└──────────────────┴──────────────────────────────────────┴────────────────────┘
```

### 2.3 这套极简工作台彻底击碎“工作台多余论”的 4 个不可替代能力
1. **3D 图钉 → 精确世界坐标返工单（Zero-Drift Pinning）**：用户直接在猫娘脚踝或额头鼻影处点一个图钉，工作台自动拾取 `Object + Vertex Group + World (X,Y,Z) + Camera Angle` 打包推给 Agent，彻底终结纯文本描述“左边那撮头发往里收一点”造成的空间漂移。
2. **原生 A/B 分屏 & 单灯 Pass 滑块（Light Pass Inspector）**：像专业影视 DI 调色台一样拖动滑块对比 `Pass 1 主光 → Pass 2 轮廓光 → Pass 3 自发光 GI → Pass 4 接地投影 → Pass 5 体积雾 + AgX Glare`，让每一束物理光线与每一次返工修改肉眼可验。
3. **跨 Agent 空间锚点契约锁（Anchor Contract）**：本次实战证明，`@stage-architect` 锁定 `CHAR_STAND_ANCHOR = (0, 0, 0.480)` 后，`@character-forge` 才能零悬空落台。工作台把这类坐标契约显性化为绿灯/红灯校验（误差 > 1mm 即标红阻断合流）。
4. **私有资产库零配置桥接（Local Asset Mount）**：一键挂载创作者本地的素体、公模发片、雕刻服饰（如 `<local_path>`），让任何外部 Agent（Codex / Claude Code / Qoder）只靠标准 MCP 协议就能安全调取私有高精部件，而非每次从球体硬搓假人。

---

## 三、支柱二：可执行“可视化配方记忆”（彻底与 `SKILL.md` 拉开代差）

### 3.1 本质差异矩阵：为什么 v0.5 记忆绝不是另一个 `SKILL.md`？

| 维度 | 普通 `SKILL.md`（静态文档） | HelloNeko v0.41 记忆（过渡版） | **HelloNeko v0.5 可执行可视化配方记忆** |
| :--- | :--- | :--- | :--- |
| **形态** | 全局纯文本 Markdown 指令 | SQLite 文本条目 + 单发束滑块 | **结构化图形学配方包（参数 JSON + 无头执行算子 + Before/After 渲染对照图 + 触发门禁规则）** |
| **执行方式** | 靠 LLM 每次重新“阅读并凭记忆写 `bpy`”——极易因 Blender 5.1 API 改版或中文节点名崩溃 | 导出文本任务包给 Agent 人工转译 | **确定性算子一键直施（Deterministic Apply）**：不靠 LLM 盲写代码，直接调用已适配 Blender 5.1.1 的校验算子应用到选中部件，并自动出 A/B 对比图 |
| **召回机制** | 全量塞进 System Prompt（长了必 Context Rot） | 按范围/关键词查文本 | **视觉缺陷驱动自动召回（Gate-Triggered Recall）**：当自动门禁检测到“薄纱暗斑/皮肤发绿/缺少 AgX”时，精准弹出对应的 1~2 条已验证配方卡片 |
| **进化闭环** | 人工改文档、无版本对照、无法回滚单部件效果 | 有版本链，但缺实机渲染对比 | **每次返工自动沉淀**：本次《星光猫娘》攻关中每一条“初版翻车 → 修复参数 → 验收高分图”直接一键固化为可复用配方卡，跨角色直接复用！ |

### 3.2 v0.5 配方记忆标准 Schema（可直接落进 `vault.sqlite`）

```json
{
  "recipe_id": "craft.cycles51.anime_skin_warm_sss.v1",
  "layer": "craft",
  "scope": { "style": "cinematic_anime_hybrid", "mmu_part": "face_skin" },
  "title": "Cycles 5.1 二次元温润皮肤（去油光 + 消绿灰鼻影）",
  "trigger_gates": ["GATE_SKIN_SSS_MUDDY", "GATE_FACE_TERMINATOR_JAGGED"],
  "blender_compat": ">=5.0.0",
  "operator": "neko_ops.apply_anime_skin_hybrid_v51",
  "params": {
    "subsurface_weight": 0.24,
    "subsurface_scale": 0.012,
    "subsurface_radius": [1.0, 0.28, 0.14],
    "specular_ior_level": 0.20,
    "roughness": 0.54,
    "diffuse_mix_factor": 0.28,
    "shadow_terminator_geometry_offset": 0.15,
    "shadow_terminator_shading_offset": 0.08
  },
  "evidence": {
    "before_thumb": "vault/objects/sha256_before_muddy_face.png",
    "after_thumb": "vault/objects/sha256_after_warm_face.png",
    "delta_score": "+2.5 / 10 (D4 皮肤与神态)"
  },
  "rework_note": "Blender 5.1 无 Subsurface Color 插槽且默认 Random Walk Radius (1,0.2,0.1) 导致鼻翼暗部发灰绿；压低 G/B 半径 + 开启 Shadow Terminator Offset 后彻底解决。"
}
```

### 3.3 首批内置的 6 张“星光猫娘实战配方卡”（零冷启动，开箱即震撼）
直接从本次绝世难题攻坚中抽取，作为 v0.5 默认预装的“官方黄金配方库”：
1. **`Smooth Cage + Shadow Terminator`**（脸部平滑法线转移 + 消除鼻梁三角锯齿影）；
2. **`Warm-SSS Non-Oily Anime Skin + Colored Bangs Shadow`**（暖桃 SSS 去油皮肤 + `Is Shadow Ray` 刘海暖紫通透投影）；
3. **`Jewel Iris + Shadowless Cornea/Eyelash`**（宝石自发光金瞳 + 关角膜/睫毛投影防黑眼圈）；
4. **`Fluffy Sheen Cloak & Chiang Hair Tufts`**（GN 毛簇 + `Sheen=0.95` + `Principled Hair (CHIANG)`，根治“白香肠毛领”）；
5. **`4-Layer Tulle Anti-Black-Artifact`**（`transparent_max_bounces=32` + `Facing^2.2` + `Translucent` + `Thin Film 280nm`，根治“黑块铁片裙”）；
6. **`Blender 5.1 AgX + Null-Scattering Volume + Dual Glare`**（适配 `scene.compositing_node_group` 新 API + 局部体积雾 + `Fog Glow` & `4-Streaks` 双层辉光 + `Light Linking` 轮廓光隔离）。

---

## 四、支柱三：125 项术语库可执行门禁（Executable Glossary Gates）

在 v0.41 中，`docs/GRAPHICS_AND_3D_GLOSSARY.md` 是静态“按 `K` 查阅的字典”。在 v0.5 中，我们把本次 `@glossary-engine` 产出的 `glossary_gates.json` + `verify_glossary_gates.py` 升级为工作台内置的 **三层自动化图形学 CI 引擎**：

### 4.1 三层自动检验流水线（全自动、无黑盒、可归因）

| 门禁层级 | 检查对象 | 核心挂钩术语（来自 125 项术语库） | 自动判定红线（Fail 即标红并推送配方记忆） |
| :--- | :--- | :--- | :--- |
| **L1 几何与锚点门禁** | `.blend` / `.glb` 网格 | Non-Manifold（非流形）、Quad Topology（四边面率）、Normal Consistency（法线一致）、Anchor Grounding（接地接触） | 非流形边 > 0；角色脚底与 `CHAR_STAND_ANCHOR` 偏离 > 2mm；薄纱相邻层间距 < 2mm（防 Z-fighting）；存在大面积穿透穿模。 |
| **L2 材质与管线节点门禁** | `.blend` 材质与渲染树（**强制按 `node.type` 检测，免疫中文节点名坑！**） | Subsurface Scattering、Sheen / Microfiber、Anisotropy、Translucency / Fresnel、GGX Microfacet、Mesh Light GI、Volumetric Scatter、AgX Color Management、Compositor Glare | 脸部/皮肤未接 SSS 或 `Subsurface Scale > 0.03`；毛绒 `Sheen Weight < 0.5`；薄纱场景 `transparent_max_bounces < 16`；未使用 `AgX`；`scene.compositing_node_group` 缺失 `CompositorNodeGlare`；角膜/睫毛未关闭 `visible_shadow`。 |
| **L3 像素与光影物理门禁** | 渲染图 PNG / EXR + 单灯 Pass 序列 | Dynamic Range（动态范围）、Shadow Crush（暗部死黑）、Highlight Clipping（高光死白）、Multi-Bounce GI Contribution（单灯能量归因） | 暗部死黑像素占比 > 18% 或高光纯白死爆 > 5%；Pass 3（自发光光带）减去 Pass 2 的像素差分能量 ≈ 0（说明自发光没真正照亮角色与立方体！）；主色调偏离目标参考图色域分布。 |

### 4.2 门禁 × 记忆 × 代理的黄金闭环（HelloNeko 真正的护城河）
1. **Agent 建模/调光完成** → 自动触发 `neko_verify_gates`（耗时 < 3 秒）；
2. **工作台红绿灯面板点亮**：例如标红 `❌ L2-Tulle: transparent_max_bounces=8 < 32（术语：Transparent Ray Depth，后果：多层薄纱出现死黑块）`；
3. **自动召回对应配方记忆**：按钮 `[一键应用配方: 4-Layer Tulle Anti-Black-Artifact]` 或 `[派发精准修复单给 Agent]`；
4. **修复后自动生成 A/B 对比图并记入试错档案**，最终一键导出带全链路推导与术语归因的交付报告。

---

## 五、v0.5 演进路线图与硬核落地清单（4 周可执行）

| 阶段 | 核心交付物 | 对应代码模块 | 验收标准（可直接写进开源 Release Note） |
| :--- | :--- | :--- | :--- |
| **Week 1：入口合一与 API 5.1 加固** | 合并 `studio` + `neko_sandbox` 为单端口工作台；内置 `blender51_compat.py`（屏蔽中文节点名与 `compositing_node_group` 差异） | `pipeline/`, `neko_sandbox/`, `blender_scripts/` | 同一界面同时支持 WebGL2 预览、图钉工单、无头 Blender 5.1.1 OptiX 渲染，零 `KeyError`/`AttributeError`。 |
| **Week 2：术语库门禁引擎接入** | 集成 `glossary_gates.json` 与 `verify_glossary_gates.py` 为 MCP 工具 `neko_verify_gates` + 右栏红绿灯面板 | `knowledge/`, `pipeline/gates/`, `frontend/` | 任意 `.blend` + 渲染图 3 秒出 10 维度量化报告，精确指向违规物体、违规节点与对应术语条目。 |
| **Week 3：可视化配方记忆上线** | `vault.sqlite` 扩展 `recipe_operator` + `evidence_thumbs`；内置 6 张《星光猫娘》黄金配方卡；上线 A/B 分屏对比滑块 | `neko_sandbox/vault/`, `blender_scripts/recipes/`, `frontend/` | 选中部件一键套用配方 → 自动触发无头 OptiX 局部渲染 → 视口拖动滑块看前后对比，支持一键撤销。 |
| **Week 4：星光猫娘旗舰基准发布** | 将本次《Hello World 星光猫娘》全套单灯 Pass 拆解、试错对比图、线框验证与技术壁垒白皮书置顶首页，替换纯牛奶盒展示 | `README.md`, `docs/BENCHMARK_HELLOWORLD.md`, `website/` | 任何外部评测者一眼看穿“普通 Blender MCP + SKILL.md”与 HelloNeko 的代差级壁垒。 |

---

## 六、一句话对外宣言（精准回击三大质疑）

> **普通 Blender MCP + `SKILL.md` 是“蒙眼给 AI 递一本静态教科书去拼积木”；HelloNeko v0.5 是“带 3D 空间真相源、125 项可执行图形学门禁与一键 A/B 渲染试做的活体配方工作台”——牛奶盒只是它的通电自检，电影级《Hello World 星光猫娘》才是它的真实战力标尺。**
