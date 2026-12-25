# 软行 · 截面与局部延伸 01
离线打开 Fountain.html。源码包中 node test.js 重建三份 OBJ。node build.js "三视图完整路径" 重建网页。无 npm 依赖。Node v24.23.0。
原图 2048 × 1152，SHA256 DDD4A15564D16979F9FA83AF55591F7FDBA3AD781662DB56FE69ADEA88D69E69。私设原图只嵌入本机网页，源码包不附原图。

## 读代码顺序
1. geometry.js 的 samples 是手读像素。画面左小腿，侧面按同高、背面取画面右腿。尾巴遮挡了背面最上圈内缘，该点为估计。没有标定相机或反推真尺寸。五圈背面宽差见 results.txt，负数为母片较窄。
2. ring(row,u) 用正面区间和侧面区间中点定中心、半宽定半轴，以相同参数角 u 建立圈间对应。四个极值不能确定斜方向的曲率。椭圆是可替换的先验。
3. slopes 取非等距三点导数，端部单边差分。喷嘴向量 D=(w dx/dz,w dy/dz,1)。倍率只调横向，避免高度折返。w=0 会在截面处竖直相接，直线桥接需单独开启 linear。
4. loft 中 t=(z-z0)/h，h=z1-z0 为有符号高差。母片 S=(1-3t²+2t³)P0+(3t²-2t³)P1+h t(1-t)[(1-t)D0-tD1]。相邻段共用 dP/dz，保证 C1，未要求 C2。对应 Fusion 的截面与出发权重思想，未复制其私有算法。
5. grow 按原始角度和高度寻址，根边 y=860、活动边 910、回落边 960。用 H(t)=3t²-2t³，在 [0,1] 外钳制。轴向系数先从 0 升至 1 再降到 0，乘方位权重 W。新位置 S'=S+W*(径向量*cos u,径向量*sin u,-延伸量)。两侧有缓冲区。H 两端导数为零，活动边和外边界一阶连续。最大斜率 1.5，限制轴向位移保证同一参数线的高度单调。活动边带动相邻区域，后段受压。这里是几何变形，没有弹性本构、长出新拓扑或防碰撞。
6. mesh 每圈 64 点，每段 12 层，周向取模焊接，上下开放。OBJ 坐标单位是像素。采样密度独立于控制点。

## 检验与限制
test.js 覆盖全圈 w=0,1,2,3，径向 -4,0,8,12，延伸 0,8,16，方位 0。err 为母片插值最大误差，jump 为步长 0.0001 的左右一阶差分差，seam 为周向接缝误差。检验根边与活动边、侧边、面朝向，未穷举所有滑块组合或证明无自交。linear / mother / grown 是同拓扑对照。不是 R0–R4 角色验收。
首轮导数法线朝内，误改面序导致测试失败。第二轮还原面序，独立修正导数法线。回滚用 mother.obj 或设置 height=length=0。
## 参考
https://help.autodesk.com/view/fusion360/ENU/?contextId=FORM-LOFT-CMD
https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.CubicHermiteSpline.html
https://help.autodesk.com/cloudhelp/2026/ENU/Alias-Tool-Palette-Reference/files/Surfaces-palette/Alias_Tool_Palette_Reference_Surfaces_palette_Surface_Tools_Common_Parameters_html.html
