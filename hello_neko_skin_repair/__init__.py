"""HelloNeko Studio v4.0 —— 跨角色零退步抗穿模、野生 AI 精修与解剖级重拓扑 Blender 插件。"""

from __future__ import annotations

bl_info = {
    "name": "HelloNeko Studio v4 (抗穿模 + AI 精修 + 解剖重拓扑)",
    "author": "HelloNeko / Ruanxing",
    "version": (4, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D 视口 > 侧边栏 (N) > HelloNeko",
    "description": (
        "全能二次元 3D 生产插件：跨角色零退步权重修复、跨物体衣服防穿模、逆 LBS 矫正形态键与驱动器、"
        "左右对称镜像、野生 AI 粗模净化与自动穿衣绑骨、面部法线/SDF/描边顶点色及解剖级重拓扑工具。"
    ),
    "category": "Rigging",
}


def register() -> None:
    from . import addon_ui, studio_panels

    addon_ui.register()
    studio_panels.register()


def unregister() -> None:
    from . import addon_ui, studio_panels

    studio_panels.unregister()
    addon_ui.unregister()
