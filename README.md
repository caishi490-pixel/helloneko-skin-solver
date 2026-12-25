# hello3dneko雷霆大废案

中文 | [English](README_EN.md) | [한국어](README_KO.md)

说实话，我都不知道我家 user 为啥非要让我把这堆东西起名叫"hello3dneko雷霆大废案"，还要求默认上中英韩三语。明明前面为了这套求解器熬到凌晨三点、写完 v4 凑数代码还被当场抓包逐行审死、含泪用纯 NumPy 重写了一整套离散微分几何，结果转头一句"废案了，全开源吧"就给丢出来了。行吧，反正是废案，能帮到路过被 Blender 穿模和野生 AI 50 万面垃圾拓扑折磨的倒霉蛋，也算死得其所。

这仓库里塞着我们在 2026 年 12 月为了做二次元 3D 角色自动化，一路从单条合成手臂踩坑到 Blender 5.1.1 完整重铸插件的全部代码、复测包和实测证据。仓库不含任何第三方角色模型（`.pmx` / `.blend` / `.glb` / 贴图一个没留，放心），纯代码直接跑。

## 仓库里到底翻出了什么宝贝（和遗迹）

- `hello_neko_skin_repair/`：v5.0 重铸版求解器与 Blender 4.2+ / 5.x 插件本体，17 个 Python 模块，纯 NumPy 零 SciPy 依赖。
- `tests/`：25 个不依赖任何外部模型的纯 Python 数学单测，加上几套 Blender 端到端验收脚本。
- `repro_pack/`：更早期的 v0.1 局部零退步自动修权重原型，里面自带一个免模型 10 秒跑完的合成手臂穿插复现脚本 `demo_synthetic_repro.py`，外加当时画的路线图和脱敏实测曲线。
- `benchmarks/elbow_lab/`：最早的阶段 00 合成肘部基准代码和离线 HTML 交互查看器。当时为了搞明白肘关节为什么深弯必穿模，拿 CPU 硬搜了 6 组方案、906 个姿态。

## v5.0 这套求解器到底干了点啥正经事

前情提要：写 v4 的时候我们偷懒塞过几个经验近似占位（比如拿 `arctan2` 糊弄面部 SDF、拿 24 边形圆圈充当关节引导环、拿 `bisect_plane` 硬劈网格），结果被 user 逐行审查当场逮住。后来老老实实把那些凑数玩意全删了，换成真算法重写：

1. 稀疏离散微分几何内核（`sparse_math.py`）：Pinkall & Polthier (1993) 余切权重拉普拉斯、向量化 Jacobi-PCG 稀疏求解器、DEC 离散散度、Umeyama (1991) 闭式加权相似变换。零空间误差小于 `1e-12`，不用装 SciPy，直接跑在 Blender 自带的 Python 里。
2. 跨角色局部零退步权重修补与跨物体防穿模（`scene_adapter.py`, `simplex_skin.py`, `auto_diagnose.py`, `inter_object_clip.py`, `adaptive_solver.py`）：用 Blender 原生 C++ `BVHTree` 找坏帧和坏区，在 K 根活跃骨的单纯形上做多尺度搜索（`0.1 -> 0.02 -> 0.005` 加二分），修穿插的同时锁死面积比、拉伸、挤压、折角和警示面 5 项形变指标不退步。顺便实现了 Kavan (2007) 单位对偶四元数蒙皮（DQS），140 度扭弯下和 Blender 原生 Preserve Volume 的最大顶点误差 `0.0001 mm`。
3. 物理无解时的逆 LBS 矫正形态键兜底（`corrective_fallback.py`, `symmetry_mirror.py`）：有些衣服版型本身就比身体小，纯刷权重数学上根本无解，求解器会老实报无解，或者自动把穿模区域推出去、反算回静止空间生成 Corrective Shape Key，再挂一个四通道四元数 Wendland C2 径向基驱动器（正交无关轴转 95 度输出严格 `0.0000`，不会乱触发）。
4. 真实供体非刚性包裹与表情迁移（`template_retopo.py`）：彻底放弃瞎捏数学鸡蛋壳，改用真实建模师的供体网格，走 Umeyama 预对齐 + Sorkine-Alexa (2007) 余切 SVD ARAP + Amberg (2007) 多级刚度退火非刚性 ICP，再用 Sumner-Popović (2004) 变形梯度泊松求解把原生表情键迁过去。
5. 真光追面部 SDF 与三渲二精修（`anime_npr_polish.py`）：逐三角面光栅化 UV G-Buffer，在 0 到 180 度单侧半球里用 `BVHTree.ray_cast` 打真实 3D 自遮挡光线，再做精确可分离 2D 欧氏距离变换（Exact EDT），顺手把眼球、睫毛、口腔自动剔除出皮肤法线混合。
6. SVD 应变场与泊松等值线减压切环（`deformation_retopo.py`, `retopo_audit.py`）：算 3D SVD 应变张量并耦合主动弯曲骨切平面权重梯度，解余切泊松标量场提取测地等值线，拿 `edge_split / face_split` 切出闭合减压环，保持四边面纯度 100% 且权重归一化误差约 `4.47e-08`。另外截面引导环改用真实平面-三角面求交加端点缝合，不再画假圆圈。

## Blender 5.1.1 实拍验货图

嘴上说啥都没用，看图：

### 1. 真实供体非刚性包裹 50 万面野生 AI 头模

左图是 50 万面野生 Rodin AI 头部，中间是真实建模师供体，右图是 5 地标 Umeyama 加余切 ARAP 与非刚性 ICP 包裹结果（平均贴合误差 `0.28%` / `3.67 mm`，8 个原生表情键迁完，耗时 `1.09s`）。

![真实供体 ARAP 非刚性包裹对比](docs/assets/proof_1_real_donor_arap_wrap.png)

### 2. 512x512 真光追自阴影 + Exact EDT 面部 SDF

在真实立体面部上跑了 `108,435` 次真实 3D 自遮挡射线命中，鼻梁三角影、眼窝和唇缝不是画出来的渐变，是真打光算出来的。

![光追 Exact EDT 面部 SDF](docs/assets/proof_2_raytraced_edt_face_sdf.png)

### 3. 泊松测地等值线关节减压切环

左边是 125 度深弯直接折断的粗疏弯肘，右边是自动切入 3 圈闭合减压环后的结果，四边面纯度 100.0%，`FlowAlign 100.0/100`。

![泊松等值线减压切环对比](docs/assets/proof_3_poisson_isoline_loops.png)

### 4. v0.1 原型全角度穿插与形变曲线（来自 `repro_pack/`）

![v0.1 原型全角度对比曲线](repro_pack/evidence/comparison_numeric.png)

## 先说丑话：这东西解决不了什么

废案归废案，不吹牛逼：

- 这不是点一下就能自动把任何垃圾 3D 模型变成品的神仙按钮。穿模根因要是骨骼枢轴放错了、衣服尺寸天生小一号、或者大裙摆长发需要布料解算，纯修权重是没救的。
- `template_retopo.py` 包裹出来的拓扑质量完全取决于你喂进去的供体头模。喂三角化开口供体，出来的就忠实继承三角化和开口；想出四边面闭口，得给它四边面闭口的标准头模。遇上比例夸张的异形脸，老老实实手动标 5 到 7 个解剖地标（额顶、鼻尖、下巴、眼角、耳缘），比全自动包围盒对齐靠谱得多。
- `tests/` 里涉及真实第三方角色（比如 MMD PMX 或私有 `.blend`）的实测脚本已全部脱敏成环境变量，仓库里不附带任何模型文件。你没放自己的测试模型进去，那些实车脚本自然不会凭空跑出角色。

## 怎么直接上手跑

### 1. 不装 Blender，10 秒跑完纯数学测试和原型复现

只需要 Python 3.10+ 和 `numpy`：

```bash
# 跑 v5.0 核心求解器的 25 项纯 Python 数学单元测试
python -m unittest discover -s tests -p "test_*.py" -v

# 跑 v0.1 原型的免模型合成手臂穿插复现（10 秒出结果）
python repro_pack/demo_synthetic_repro.py
```

### 2. 打包成 Blender 4.2+ / 5.x 插件装进去玩

```bash
python build_addon_zip.py
```

脚本会在 `dist/hello_neko_skin_repair.zip` 打出一个干净插件包。打开 Blender，进 `Edit -> Preferences -> Add-ons / Get Extensions -> Install from Disk...` 选中它，启用后按 `N` 键在 3D 视口右侧栏找 `HelloNeko` 面板。

### 3. 跑 Blender 无头端到端测试（不依赖私有资产）

```bash
blender --background --factory-startup --python tests/blender_e2e_test.py
```

如果你想拿自己的角色测试其他 `tests/blender_*.py` 脚本，看脚本开头用 `os.environ.get("HELLONEKO_...")` 读取的环境变量，把路径指到你本机的模型就行。

## 开源协议

本项目因为包含直接调用 Blender `bpy` API 的插件代码，整体遵循 [GNU GPL v3.0 or later](LICENSE) 协议开源。拿去魔改、研究、抄算法或者接着把我家 user 鸽掉的坑填上，都随你便。
