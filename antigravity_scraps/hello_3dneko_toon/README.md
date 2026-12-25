# Hello 3DNeko 三渲二预览 · 中文版 0.1.0

适用于 Blender 4.3 和 5.3。插件通过独立的 Blender 进程读取磁盘上的模型，当前场景中的未保存修改不会参与渲染。导出的工程用于静态预览，未保留动画和骨骼控制器。

## 安装与首次使用

1. 打开 Blender 的「编辑 → 偏好设置 → 插件」，在右上角菜单选「从磁盘安装」，选择 Hello3DNeko-Toon-0.1.0-zh.zip。安装时保持 ZIP 原样。
2. 搜索「3DNeko」，确认已启用「Hello 3DNeko 三渲二预览」。回到 3D 视图，按 N 打开侧栏，选择「3DNeko」。
3. 选择模型文件和可写的输出目录。工程未保存时请用绝对路径。支持 GLB、glTF、BLEND、OBJ、FBX、PMX。外置贴图及 glTF 的 BIN 文件应保留原有相对位置。
4. 选择预设。初次试渲可用 512 像素和 8 次采样。高清对比可选 1536 像素和 32 次采样。
5. 点击「生成三渲二预览」，完成后点「打开结果目录」。每次运行会新建带时间戳的子目录。默认会保存可打开的 Blender 工程，按 F12 渲染正面。

## 选择预设

| 面板名称 | 命令行名称 | 使用建议 |
|---|---|---|
| 柔和面部 | `anime_soft_face` | 普通彩模首选。按材质名识别面部、睫毛和眼影，关闭附加描边 |
| 清透番剧 | `anime_clean` | 三档明暗、轮廓高光与描边 |
| 暖调手办 | `anime_warm` | 暖色暗部与柔和明暗过渡 |
| 描边灰模 | `anime_grey_clay` | 检查轮廓与体块分界 |
| 雕塑灰模 | `sculpt_clay` | 连续明暗和接触阴影 |
| 昔涟 V6 | `cyrene_v6` | 选择原版昔涟角色 PMX，跳过弓。按髪和顏材质生成分段高光、刘海浅影与腮红 |
| 星笺 V6 | `starletter_v6` | 选择已构建的 Starletter-V6.glb，使用其顶点色与专用特写比例 |

PMX 需要在同一版本的 Blender 中安装并启用 MMD Tools，保存偏好设置后重启。模型、贴图、MMD Tools 均须自行准备。两个 V6 预设针对特定资产，高光和面部阴影带有静态着色，换灯后不会完全跟随光源。通用模型请优先选择前五项。

## 找到输出与排错

- `front.png`、`three_quarter_left.png`、`three_quarter_right.png`、`side.png`、`back.png` 和 `closeup_face.png` 分别为正面、左前、右前、侧面、背面和特写。
- `contact_sheet.png` 为两列三行总览。预设同名的 `.blend` 工程包含六个相机。勾选「不保存工程」后只导出图片、清单和日志。
- `render_manifest.json` 记录生效参数、输入摘要与复现命令。复现时请在解压后的插件目录运行，按实际位置核对 `--input`。命令行重复指定同一目录会覆盖同名结果。
- 失败时打开本次目录的 `render.log`，查看末尾错误。请检查模型是否可见、贴图是否齐全、是否启用 MMD Tools。显存不足时先降低分辨率。日志可能包含本机路径，对外分享前请检查。
- 如果面部未识别，请检查材质名，例如 `Face`、`Head`、`睫毛`。没有眼部定位信息时特写按上方包围盒取景。

## 独立运行核心代码

解压 ZIP，进入包含本说明的 `hello_3dneko_toon` 文件夹，在该目录打开 PowerShell。以下示例使用已加入 PATH 的 blender 命令。也可将命令开头替换为调用运算符 & 加带引号的 Blender 可执行文件路径。

无需模型即可试渲。第二条命令用于自行准备的彩模。

```powershell
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P core/toon_render_preview.py -- --demo color --preset anime_clean --resolution 512 --samples 8 --output-dir demo
blender -b --disable-autoexec --python-exit-code 1 -P core/toon_render_preview.py -- --input "角色.glb" --preset anime_soft_face --resolution 1024 --samples 32 --output-dir result
```

昔涟角色请保留原始材质名和贴图目录，运行 PMX 示例时不要添加恢复出厂设置的参数。

```powershell
blender -b --disable-autoexec --python-exit-code 1 -P core/toon_render_preview.py -- --input "星穹铁道—昔涟5.pmx" --preset cyrene_v6 --resolution 1536 --samples 32 --output-dir cyrene
```

星笺 V5 的构建工具仅接受对应的原始彩模，先校验 SHA-256，再生成新文件。已有 V6 时直接运行第二条。

```powershell
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P core/starletter_v6.py -- --input "Starletter-V5.glb" --output "Starletter-V6.glb"
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P core/toon_render_preview.py -- --input "Starletter-V6.glb" --preset starletter_v6 --resolution 1536 --samples 32 --output-dir starletter
```

## 源码与授权

插件入口为 `__init__.py`。渲染核心、辅助函数、昔涟着色与星笺构建脚本位于 `core`。仅在 Blender 的 Python 环境运行。可选的 Pillow 不存在时由 Blender 拼图。

本包基于 Hello 3DNeko 的 Blender 子进程脚本修改，增加中文面板、独立辅助模块和 V6 适配。按 GNU GPL 第 3 版或更新版本发布，完整条款见 `LICENSE-GPL-3.0-or-later.txt`。软件不提供担保，输入模型与贴图的授权独立于本软件。
