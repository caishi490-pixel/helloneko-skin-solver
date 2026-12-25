# SPDX-License-Identifier: GPL-3.0-or-later
"""Hello 3DNeko 三渲二预览插件。"""
bl_info = {
    "name": "Hello 3DNeko 三渲二预览",
    "author": "Hello 3DNeko contributors",
    "version": (0, 1, 0),
    "blender": (4, 3, 0),
    "location": "视图3D > 侧栏 > 3DNeko",
    "description": "在 Blender 中运行可复现的无头三渲二预览。",
    "category": "渲染",
}

import bpy
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "core" / "toon_render_preview.py"


PRESETS = (
    ("anime_soft_face", "柔和面部", "减轻脸部硬阴影，关闭额外描边"),
    ("anime_clean", "清透番剧", "保留原色与赛璐璐描边"),
    ("anime_warm", "暖调手办", "暖色分层与轮廓光"),
    ("anime_grey_clay", "描边灰模", "检查轮廓和明暗分界"),
    ("sculpt_clay", "雕塑灰模", "检查连续明暗和接触阴影"),
    ("cyrene_v6", "昔涟 V6", "请选择昔涟原版角色 PMX，保留官方贴图并增加高光和浅影"),
    ("starletter_v6", "星笺 V6", "请选择 Starletter V6 彩色 GLB，保留已生成的顶点色"),
)
_job = None
_status = ""


def _refresh():
    global _job, _status
    code = _job.poll()
    if code is None:
        return 1.0
    _job = None
    _status = "预览已完成" if code == 0 else "渲染失败，请查看 render.log"
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class N3D_OT_toon_preview(bpy.types.Operator):
    """启动独立 Blender 进程，避免占用当前界面。"""
    bl_idname = "n3d.toon_preview"
    bl_label = "生成三渲二预览"
    bl_options = {"REGISTER"}

    def execute(self, context):
        global _job, _status
        if _job is not None:
            self.report({"WARNING"}, "已有预览正在生成")
            return {"CANCELLED"}
        scene = context.scene
        source = Path(bpy.path.abspath(scene.n3d_toon_input)).resolve()
        if not source.is_file():
            self.report({"ERROR"}, "请选择存在的模型文件")
            return {"CANCELLED"}
        if not scene.n3d_toon_output or (scene.n3d_toon_output.startswith("//") and not bpy.data.filepath):
            self.report({"ERROR"}, "请先选择输出目录，未保存的工程请使用绝对路径")
            return {"CANCELLED"}
        if scene.n3d_toon_preset=="cyrene_v6" and source.suffix.lower() != ".pmx":
            self.report({"ERROR"}, "昔涟 V6 需要原始角色 PMX 文件")
            return {"CANCELLED"}
        output = Path(bpy.path.abspath(scene.n3d_toon_output)).resolve()
        output /= datetime.now().strftime("%Y%m%d_%H%M%S_%f") + "_" + scene.n3d_toon_preset
        argv = [bpy.app.binary_path, "-b", "--disable-autoexec", "--python-exit-code", "1",
                "--python", str(CORE), "--", "--input", str(source),
                "--output-dir", str(output), "--preset", scene.n3d_toon_preset,
                "--resolution", str(scene.n3d_toon_resolution), "--samples", str(scene.n3d_toon_samples)]
        if scene.n3d_toon_no_blend:
            argv.append("--no-save-blend")
        try:
            output.mkdir(parents=True, exist_ok=False)
            with (output/"render.log").open("wb") as log:
                _job = subprocess.Popen(argv, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _status = "正在后台渲染…"
        context.window_manager.n3d_last = str(output)
        bpy.app.timers.register(_refresh, first_interval=1, persistent=True)
        self.report({"INFO"}, "已启动预览，完成后可打开结果目录")
        return {"FINISHED"}


class N3D_PT_toon_preview(bpy.types.Panel):
    """三渲二预览设置面板。"""
    bl_label = "三渲二预览"
    bl_idname = "N3D_PT_toon_preview"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "3DNeko"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        layout.prop(scene, "n3d_toon_input", text="模型")
        layout.prop(scene, "n3d_toon_output", text="输出目录")
        layout.prop(scene, "n3d_toon_preset", text="预设")
        layout.prop(scene, "n3d_toon_resolution", text="分辨率")
        layout.prop(scene, "n3d_toon_samples", text="采样数")
        layout.prop(scene, "n3d_toon_no_blend", text="不保存工程")
        row = layout.row()
        row.enabled = _job is None
        row.operator(N3D_OT_toon_preview.bl_idname, icon="RENDER_STILL")
        if _status:
            layout.label(text=_status)
        if context.window_manager.n3d_last:
            layout.operator("wm.path_open",text="打开结果目录",icon="FILE_FOLDER").filepath = context.window_manager.n3d_last


classes = (N3D_OT_toon_preview, N3D_PT_toon_preview)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.n3d_last = bpy.props.StringProperty(options={'SKIP_SAVE'})
    bpy.types.Scene.n3d_toon_input = bpy.props.StringProperty(subtype="FILE_PATH", default="")
    bpy.types.Scene.n3d_toon_output = bpy.props.StringProperty(subtype="DIR_PATH", default="")
    bpy.types.Scene.n3d_toon_preset = bpy.props.EnumProperty(items=PRESETS, default="anime_soft_face")
    bpy.types.Scene.n3d_toon_resolution = bpy.props.IntProperty(default=1024, min=32, max=8192)
    bpy.types.Scene.n3d_toon_samples = bpy.props.IntProperty(default=32, min=1, max=4096)
    bpy.types.Scene.n3d_toon_no_blend = bpy.props.BoolProperty(default=False)


def unregister():
    global _job, _status
    if bpy.app.timers.is_registered(_refresh):
        bpy.app.timers.unregister(_refresh)
    _job, _status = None, ""
    del bpy.types.WindowManager.n3d_last
    for name in ("n3d_toon_no_blend", "n3d_toon_samples", "n3d_toon_resolution", "n3d_toon_preset", "n3d_toon_output", "n3d_toon_input"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
