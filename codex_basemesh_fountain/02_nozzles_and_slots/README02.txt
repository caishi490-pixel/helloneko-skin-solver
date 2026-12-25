喷泉 02 | node cases.js 导出四组 OBJ。node test.js 跑基础曲面回归。node build.js 原图路径 生成离线网页。直接打开已交付网页无需 Node。
geometry.js 的 mesh() 以 16 个固定角度划分扇区。off 为关闭的编号数组，span 0 贯通，1 到 4 指定圈间区段。每面生成前检查扇区，跳过关闭区。顶点按需建立。网页展示单层网格，OBJ 不带修改器。
Blender 后台运行 blender -b --factory-startup -P verify.py 生成 Nozzles.blend，使用 blender -b Nozzles.blend -P verify.py -- --verify 复验。单位沿用原图像素。two 样例启用平滑、厚度 1、倒角宽 0.22、3 段。单层开口边数 one 160、two 168、seam 168、slot 208。two 加厚后欧拉示性数 -2，边界边 0，开口有侧壁。检查限这四例，未做全局自交检测。
