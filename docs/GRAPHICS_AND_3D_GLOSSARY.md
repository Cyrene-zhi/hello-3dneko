# Hello 3DNeko 图形学、视觉渲染与 AI 3D 建模术语表（125 项完整版）

> **设计目标**：将模糊的视觉感受转化为精准的图形学、物理渲染与 3D 拓扑工艺术语，让人类创作者、Studio 工作台与外部 AI Agent 共用同一份权威词表。
>
> **适用域说明**：
> - `[通用]`：AI 生图、视频生成、3D 引擎及 Shader 编写均有效。
> - `[引擎]`：仅限 3D 引擎（Blender / UE / Unity / Three.js）、渲染管线与 Shader 代码开发。
> - `[生图]`：强视觉风格化特征，在 AI 图像与三视图/贴图重绘中效果极佳。
> - `[3D管线]`：Hello 3DNeko AI 3D 资产生产、拓扑重整、UV 烘焙、服装绑定与硬表面精修专属术语。

---

## 1. 光照（Lighting）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **PBR** (Physically Based Rendering / 基于物理的渲染) | 材质在不同光照下表现符合现实物理规律 | 能量守恒、微表面理论、Metallic/Roughness | `[通用]` |
| **Linear Color Space** (线性色彩空间) | 光照混合自然，暗部不发脏、不过暗 | 贴图去 Gamma (sRGB→Linear)，渲染后转回 sRGB | `[引擎]` |
| **HDR Rendering** (高动态范围渲染) | 强光刺眼但保留细节，不死白 | 浮点帧缓冲 (FP16/FP32)，亮度值可大于 1.0 | `[通用]` |
| **Global Illumination / GI** (全局光照) | 红墙反光把白地板染红，间接光自然 | 计算光线经过表面反射后的间接照明 (Indirect Light) | `[通用]` |
| **Multi-bounce GI** (多次反弹全局光照) | 室内无直射光处依然有柔和层次感 | 光线反弹次数 >= 2，常见于 Lumen / Lightmap | `[通用]` |
| **Path Tracing** (路径追踪) | 照片级真实感，画面随采样从噪点收敛 | 蒙特卡洛积分，随机追踪完整光线路径 | `[通用]` |
| **Light Probes** (光照探针) | 动态物体进入阴影区时受光平滑变暗 | 空间采样点存储球谐函数 (SH) 编码间接光 | `[引擎]` |
| **IBL** (Image-Based Lighting / 基于图像的光照) | 金属表面映出完整天空与环境色调 | 使用 HDRI 环境贴图作为全向光源 | `[通用]` |
| **Area Lights** (面光源) | 灯管、窗户等大面积发光，阴影边缘柔和 | 矩形/圆盘/管状发光体，区别于点光源 | `[通用]` |
| **IES Profiles** (配光文件) | 射灯在墙面投出特定弧度与明暗光斑 | 真实灯具的 3D 光强分布数据表 | `[通用]` |
| **Clustered Lighting** (光源聚类) | 场景存在数百盏动态灯依然流畅 | 将视锥体切分为 3D 网格 (Froxels) 分批剔除光源 | `[引擎]` |
| **Emissive Surfaces** (自发光表面) | 霓虹灯、屏幕、岩浆自身发光并照亮周围 | 材质自发光通道 (Emission)，配合 GI 与 Bloom | `[通用]` |
| **Caustics** (焦散) | 泳池底、玻璃杯旁晃动的锐利光网 | 光线经曲面折射/反射后在局部汇聚 | `[通用]` |
| **Physically Based Sun & Sky** (物理太阳与天空) | 正午发白、黄昏泛橙的自然天光变化 | 结合瑞利/米氏散射与太阳高度角实时计算 | `[通用]` |

---

## 2. 阴影（Shadows）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **Shadow Maps** (阴影贴图) | 物体遮挡光线在地面投射基础阴影 | 从光源视角渲染深度图 (Depth Buffer) 进行比对 | `[引擎]` |
| **Cascaded Shadow Maps / CSM** (级联阴影贴图) | 近处阴影锐利，远处阴影无明显锯齿 | 按相机距离将视锥分段，分配不同分辨率阴影图 | `[引擎]` |
| **Virtual Shadow Maps / VSM** (虚拟阴影贴图) | 树叶、铁丝等极细物体也能投出清晰阴影 | 超高分辨率虚拟纹理分页按需渲染（如 UE5） | `[引擎]` |
| **Soft Shadows (PCF / PCSS)** (软阴影) | 阴影离接触点越远边缘越柔和散开 | PCF 周边采样模糊；PCSS 基于遮挡物距离算半影 | `[通用]` |
| **Contact Shadows** (接触阴影) | 鞋底、杯底紧贴接触面的极细黑影 | 屏幕空间短距离光线步进，弥补 Shadow Map 精度 | `[通用]` |
| **Ambient Occlusion (SSAO / GTAO)** (环境光遮蔽) | 墙角、缝隙、褶皱处自然变暗，增加立体感 | 估算半球内被周围几何体遮挡的环境光比例 | `[通用]` |
| **Shadow Acne** (阴影痤疮) | 迎光面出现条纹状自阴影黑斑（渲染缺陷） | 深度图精度不足导致自遮挡，需调 Depth Bias | `[引擎]` |
| **Peter-panning** (彼得潘悬浮) | 物体与影子脱节，像浮在空中（渲染缺陷） | Depth Bias 调得过大导致阴影偏移 | `[引擎]` |
| **Specular Occlusion** (高光遮蔽) | 缝隙深处压暗不合理的环境高光反射 | 结合 AO 与法线/视线夹角衰减间接高光 | `[引擎]` |
| **Capsule Shadows** (胶囊阴影) | 角色脚下柔和跟随的间接光软影 | 用简化胶囊体代理骨骼，低成本计算方向性遮蔽 | `[引擎]` |

---

## 3. 材质与表面（Materials & Surfaces）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **GGX Microfacet Model** (GGX 微表面模型) | 金属高光中心极亮，边缘拖出自然长尾 | 法线分布函数 (NDF)，现代 PBR 标准高光模型 | `[引擎]` |
| **Clearcoat** (清漆层) | 车漆、碳纤维外层那层透明硬质反光壳 | 双层 BRDF，在底层材质上叠加独立镜面层 | `[通用]` |
| **Sheen** (绒面光泽) | 天鹅绒、丝绸、水蜜桃边缘的柔和绒光 | 掠射角（Grazing Angle）反向散射高光 | `[通用]` |
| **Anisotropy** (各向异性) | 拉丝金属、黑胶唱片、头发上的拉长条状高光 | 沿切线方向拉伸微表面粗糙度分布 | `[通用]` |
| **Subsurface Scattering / SSS** (次表面散射) | 逆光耳朵透红、玉石/皮肤/蜡烛的温润通透感 | 光线穿透表面在内部散射后从另一点射出 | `[通用]` |
| **Translucency / Transmission** (半透明与透射) | 磨砂玻璃、纱帘、树叶透光且模糊见影 | 结合折射率 (IOR)、粗糙度与厚度衰减 | `[通用]` |
| **Thin-film Interference** (薄膜干涉) | 肥皂泡、油膜、甲虫壳上的流动彩虹色 | 光波在极薄介质上下表面反射产生相位干涉 | `[通用]` |
| **Fresnel Effect** (菲涅尔效应) | 斜看水面全是倒影，垂直看能见底 | 反射率随视线与法线夹角增大而急剧增强 | `[通用]` |
| **Roughness / Metalness** (粗糙度/金属度工作流) | 同一材质上兼有镜面锃亮与磨砂粗糙 | Roughness 控制高光扩散，Metallic 控制导体属性 | `[引擎]` |
| **Normal Mapping** (法线贴图) | 平坦几何体打光后呈现出精细凹凸纹理 | 用 RGB 通道存储切线空间法线偏移，不改轮廓 | `[引擎]` |
| **Parallax Occlusion Mapping / POM** (视差遮蔽贴图) | 砖缝、浮雕斜看时有真实深度和互相遮挡 | 视线在高度图上做光线步进 (Ray Marching) 偏移 UV | `[引擎]` |
| **Displacement & Tessellation** (置换与曲面细分) | 石墙边缘轮廓真实凸起，剪影不再平直 | 细分网格顶点并沿法线按高度图真实位移 | `[引擎]` |
| **Detail Maps** (细节贴图) | 镜头极近距离仍可见皮肤毛孔、织物细纹 | 高频平铺的微法线/粗糙度贴图叠加在主贴图上 | `[引擎]` |
| **Triplanar Mapping** (三平面贴图) | 陡峭悬崖侧面贴图不拉伸成“面条” | 沿世界坐标 XYZ 三轴投影纹理并按法线混合 | `[引擎]` |
| **Anti-tiling / Texture Bombing** (防平铺) | 大面积草地、沙漠看不出重复的拼砖感 | 随机旋转/偏移 UV、Voronoi 噪声混合或双层混合 | `[引擎]` |
| **Decals** (贴花) | 墙面弹孔、血迹、脚印、涂鸦、干涸水渍 | 延迟渲染阶段将 2D 纹理投影叠加到场景几何体 | `[引擎]` |
| **Wear Masks** (磨损遮罩) | 机甲棱角掉漆、螺丝缝隙积灰生锈 | 基于曲率图 (Curvature) 与 AO 自动混合材质层 | `[通用]` |
| **Wetness / Puddles** (湿润与水洼) | 雨后地面变深反光，低洼处形成镜面积水 | 降低 Roughness、压暗 Albedo、高度图混合平滑法线 | `[通用]` |
| **Snow Accumulation** (积雪) | 屋顶与岩石朝上的面自然覆盖厚雪 | 按世界空间法线 Y 轴分量 (N dot Up) 混合积雪材质 | `[通用]` |
| **Texel Density** (纹素密度) | 全场景贴图清晰度统一，无局部模糊 | 单位物理面积对应的贴图像素数 (px/m) 保持一致 | `[引擎]` |
| **Photogrammetry Materials** (摄影测量材质) | 岩石、树皮逼真度等同实拍扫描 | 多角度实拍照片重建高模并烘焙 PBR 贴图集 | `[通用]` |

---

## 4. 反射（Reflections）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **SSR** (Screen Space Reflections / 屏幕空间反射) | 地面有实时倒影，但物体出画面边缘倒影消失 | 仅在当前屏幕深度缓冲内追踪反射光线 | `[引擎]` |
| **Ray-traced Reflections** (光线追踪反射) | 镜子与车窗能准确映出镜头背后的物体 | 基于 BVH 加速结构在完整 3D 场景中发射反射射线 | `[通用]` |
| **Planar Reflections** (平面反射) | 平静湖面、大镜子呈现 100% 完整精准倒影 | 沿反射面对称放置副相机重新渲染一次场景 | `[引擎]` |
| **Box Projection** (反射探针盒体投影) | 室内金属映出的房间透视关系随视角准确移动 | 将 Cubemap 投影到房间包围盒上修正视差 | `[引擎]` |
| **Glossy Reflections** (光泽反射) | 磨砂金属、抛光木地板上模糊扩散的倒影 | 基于材质 Roughness 采样不同 Mip 级别或多重射线 | `[通用]` |

---

## 5. 空气与水（Atmosphere & Water）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **Atmospheric Scattering** (大气散射) | 天空从头顶深蓝自然过渡到地平线浅白/橙红 | 瑞利散射（蓝天）+ 米氏散射（太阳周围光晕） | `[通用]` |
| **Aerial Perspective** (空气透视) | 远山层层变淡、发蓝，拉出宏大空间纵深 | 随距离增加，大气散射光逐渐覆盖物体原色 | `[通用]` |
| **God Rays / Crepuscular Rays** (丁达尔光柱) | 阳光穿过树冠、窗格切出肉眼可见的光束 | 体积光散射或屏幕空间径向模糊后处理 | `[通用]` |
| **Volumetric Fog** (体积雾) | 车灯、手电筒在雾中照出立体的光锥与阴影 | 3D 视锥体素网格 (Froxel) 实时累积散射与消光 | `[通用]` |
| **Volumetric Clouds** (体积云) | 飞机可穿入、具有厚薄与自阴影的立体真云 | 3D 噪声场 (Perlin-Worley) 配合光线步进渲染 | `[通用]` |
| **Height Fog** (高度雾) | 仅贴合山谷、湖面低洼处弥漫的薄雾 | 雾气密度随世界空间海拔高度指数衰减 | `[通用]` |
| **Rain Streaks / Splashes** (雨丝与水花) | 斜落雨线、地面涟漪与飞溅水花 | 粒子系统 + 材质动态波纹法线贴图 | `[通用]` |
| **FFT Ocean** (快速傅里叶变换海洋) | 真实起伏、无重复周期的复杂海浪 | 频域生成海浪谱 (Phillips/JONSWAP) 再经 IFFT 转空间域 | `[引擎]` |
| **Foam / Whitecaps** (泡沫与白浪) | 浪尖翻白沫、礁石与海岸线拍打出的白边 | 基于波峰雅可比行列式 (Jacobian) 与水深差生成 | `[通用]` |
| **Shoreline Wetness** (岸边湿润带) | 海浪退去后沙滩留下的深色反光湿痕 | 随波浪高度动态衰减的 Roughness 与 Albedo 压暗 | `[通用]` |
| **Underwater Scattering & Absorption** (水下散射与吸收) | 潜得越深越蓝暗，红光最先消失 | 比尔-朗伯定律 (Beer-Lambert Law) 按波长衰减光强 | `[通用]` |
| **Refraction** (折射) | 透过水波、玻璃、热浪看背后物体发生扭曲 | 斯涅尔定律 (Snell's Law)，基于介质折射率 (IOR) 偏移采样 | `[通用]` |

---

## 6. 镜头与后处理（Camera & Post-Processing）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **Tone Mapping (ACES / AgX)** (色调映射) | 高光柔和滚落不死白，暗部有层次，电影感核心 | 将 HDR 宽色域亮度曲线压缩映射至 SDR 显示范围 | `[通用]` |
| **Eye Adaptation / Auto Exposure** (人眼适应/自动曝光) | 出山洞瞬间晃白，1-2 秒后平滑恢复清晰 | 统计画面亮度直方图，随时间平滑插值曝光值 (EV) | `[引擎]` |
| **Color Grading / LUT** (调色与查找表) | 全片统一呈现特定的电影氛围色调 | 使用 3D LUT (Look-Up Table) 进行色彩空间重映射 | `[通用]` |
| **White Balance** (白平衡) | 室内暖黄、阴天冷蓝的色温倾向 | 调整色温 (Temperature, K) 与色调 (Tint) | `[通用]` |
| **Depth of Field & Bokeh** (景深与散景) | 主体锐利，前后景虚化且点光源呈圆形/多边形光斑 | 基于光圈 (f-stop)、焦距与弥散圆 (CoC) 半径计算 | `[通用]` |
| **Motion Blur** (运动模糊) | 甩镜头、高速挥刀时产生的动态拖影 | 基于相机与物体运动速度缓冲 (Velocity Buffer) 沿轨迹采样 | `[通用]` |
| **Bloom** (泛光) | 路灯、霓虹、刀光周围晕开柔和光圈 | 提取亮度大于阈值的像素，多级降采样高斯模糊后叠加 | `[通用]` |
| **Lens Flare** (镜头光晕) | 直视太阳或强光时斜向排列的彩色光斑/炫光 | 模拟光线在多层镜头镜片内部的反射与衍射 | `[通用]` |
| **Chromatic Aberration** (色差) | 画面边缘出现轻微错位的红蓝/紫绿重边 | 模拟镜片对不同波长光折射率差异，偏移 RGB 通道 | `[通用]` |
| **Vignette** (暗角) | 画面四角自然压暗，视线聚焦中心 | 按像素到屏幕中心的径向距离衰减亮度 | `[通用]` |
| **Film Grain** (胶片颗粒) | 画面铺满细腻动态噪点，消除数码塑料感 | 叠加模拟银盐胶片感光颗粒的动态噪声层 | `[通用]` |
| **Lens Distortion** (镜头畸变) | 广角边缘直线微弯（桶形/枕形畸变） | 屏幕后处理阶段对 UV 进行径向非线性弯曲 | `[通用]` |
| **Halation** (胶片光渗) | 霓虹与高光边缘外圈透出的暖红色柔光 | 模拟强光穿透胶片乳剂层后从片基反射回红光层 | `[生图]` |

---

## 7. 画面优化与瑕疵（Artifacts & Anti-Aliasing）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **Anti-Aliasing (MSAA / SMAA / FXAA)** (抗锯齿) | 消除斜线、屋檐边缘的阶梯状锯齿 | MSAA 多重采样；FXAA/SMAA 基于边缘检测的后处理平滑 | `[引擎]` |
| **TAA** (Temporal Anti-Aliasing / 时间抗锯齿) | 消除镜头移动时远处细栏杆、树叶的闪烁 | 抖动相机亚像素位置，混合多帧历史画面 | `[引擎]` |
| **Ghosting** (重影) | 运动物体身后拖出半透明残影（TAA 常见副作用） | 历史帧像素未正确剔除，需改进邻域钳制 (Neighborhood Clamping) | `[引擎]` |
| **Mipmaps** (多级渐远纹理) | 消除远处草地、地砖闪烁的噪点雪花 | 预先生成逐级减半分辨率的贴图链，按距离切换 | `[引擎]` |
| **Anisotropic Filtering** (各向异性过滤) | 解决斜看马路时前方地面糊成一片的问题 | 沿屏幕投影长轴方向做非对称多次纹理采样 (如 16x AF) | `[引擎]` |
| **Specular Antialiasing** (高光抗锯齿) | 消除金属边缘、法线细节处乱闪的像素级噪点 | 基于法线方差自动提高远处的局部 Roughness | `[引擎]` |
| **Blue Noise Dithering** (蓝噪声抖动) | 消除天空与暗部渐变的一圈圈断层色阶 (Banding) | 在量化前叠加高频蓝噪声，人眼最不易察觉 | `[引擎]` |
| **Temporal Upscaling** (时间超分辨率) | 低分辨率渲染出接近原生 4K 的清晰度 | 结合运动矢量与多帧历史重建高分画面 (DLSS/FSR/TSR) | `[引擎]` |
| **Denoising** (降噪) | 将低采样光追画面的满屏麻点瞬间抹平 | 时空滤波 (SVGF) 或 AI 神经网络重建 (NRD/OptiX/OIDN) | `[引擎]` |

---

## 8. 几何与细节（Geometry & Details）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **Alpha to Coverage** (透明度转覆盖率) | 铁丝网、树叶边缘利落柔和，无生硬狗牙 | 将 Alpha 值转为 MSAA 子样本覆盖掩码，免去排序 | `[引擎]` |
| **Order-Independent Transparency / OIT** (顺序无关透明) | 多层玻璃、烟雾叠加前后关系不穿帮 | 无需 CPU 排序即可正确混合多层半透明像素 | `[引擎]` |
| **Hair Strands** (发丝渲染) | 头发丝丝分明，逆光有双层各向异性高光 | 基于独立曲线几何体 + Marschner/Kajiya-Kay 着色模型 | `[通用]` |
| **Cloth Simulation** (布料模拟) | 披风、裙摆随动作与风力自然飘动、碰撞 | 质点-弹簧系统或 XPBD 约束求解 | `[通用]` |
| **Blend Shapes / Morph Targets** (混合形状) | 皱眉、抿嘴、微表情等细腻面部形变 | 预先雕刻多个表情顶点状态，按权重线性插值 | `[引擎]` |
| **Beveled Edges** (倒角边) | 桌子、机甲棱角上那条细微的反光亮边 | 对硬表面 90 度直角做微小切角，打破 CG 廉价感 | `[通用]` |
| **Virtualized Geometry** (虚拟化几何) | 镜头无限贴近山石雕像依然丝滑无折角 | 自动将亿级多边形拆分为微网格簇按像素级动态 LOD (如 Nanite) | `[引擎]` |
| **Silhouette Detail** (剪影细节) | 轮胎、拱门外轮廓圆润饱满，无多边形折线 | 优先保证物体边缘轮廓的顶点分段密度 | `[通用]` |

---

## 9. 自然与生态（Nature & Environment）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **Foliage Translucency** (树叶透光) | 树叶逆光透出鲜活的嫩绿色 | 简化次表面散射 + 背面光照传输 (Back-lighting) | `[通用]` |
| **Hierarchical Wind Animation** (三层风动画) | 树干慢晃、树枝中摆、树叶高频微抖 | 顶点着色器按顶点色权重分三层叠加不同频率正弦波 | `[引擎]` |
| **Grass Blades** (草叶渲染) | 一根根独立挺立、随风整片倒伏的真草 | GPU Instancing 批量实例化几何草片，取代十字纸片 | `[通用]` |
| **Procedural Scattering** (程序化散布) | 漫山石头、野花分布自然，无人工摆放感 | 基于坡度、高度、噪声与泊松盘采样自动生成点云 (如 PCG) | `[引擎]` |
| **Biomes** (生物群系规则) | 雪线以上无树、河畔自动生芦苇 | 按海拔、湿度、温度等环境参数划分生态分布规则 | `[通用]` |
| **L-systems** (L-系统 / 树木生长模型) | 整片森林每棵树的枝杈形态各异且符合植物学 | 基于形式文法递归迭代生成分形枝干结构 | `[引擎]` |
| **Leaf Litter** (落叶层) | 树根底下自然过渡堆积的枯枝败叶 | 结合地表贴花与微几何散布，消除树干与地面硬接缝 | `[通用]` |
| **Terrain Blending** (地形混合) | 巨石像从泥土里长出来，底座无生硬接缝 | 基于高度图或虚拟纹理 (RVT) 将地表材质无缝晕染到物体底部 | `[引擎]` |
| **Erosion** (侵蚀地貌) | 山坡上被雨水、风沙冲刷出的自然沟壑纹理 | 水力侵蚀 (Hydraulic) 与热力侵蚀 (Thermal) 物理模拟 | `[通用]` |

---

## 10. AI 3D 建模与几何拓扑工艺（AI 3D Modeling & Pipeline）

| 标准术语 (EN / CN) | 视觉特征 (Visual Cue) | 核心机制 / 关键参数 (Mechanism / Params) | 适用域 |
| :--- | :--- | :--- | :--- |
| **40-deg Open A-Pose** (40度张开 A-Pose) | 角色双臂自然下垂张开约40度，腋下与裙摆不粘连 | 降低多视角 3D 生成粘模与绑骨权重串扰的标准姿态 | `[3D管线]` |
| **Orthogonal Turnaround Sheet** (正交三视图) | 正面、侧面、背面水平并排、头脚齐平、纯白 #FFFFFF 底 | AI 3D 建模多视图输入基础，消除透视畸变与比例偏移 | `[3D管线]` |
| **Modular Breakdown Sheet** (服装/部件刀版图) | 外套、内裙、束腰、挂件彼此分离铺平在白底上 | 逐件独立 3D 生成与替换，避免多层衣物粘连成实心块 | `[3D管线]` |
| **Quad Topology & Quad Ratio** (四边面拓扑与四边面率) | 网格布线如规则棋盘格流向，动画弯曲不折皱 | 四边面占比通常要求 >= 95%，保障细分、UV 与蒙皮形变 | `[3D管线]` |
| **Valence-4 Pole** (4价顶点 / 规则极点) | 网格交叉点多为“十字四线”，表面着色无星状拉扯 | 统计 4 条边汇聚顶点比例，高 Valence-4 率代表干净环线 | `[3D管线]` |
| **Non-Manifold Geometry** (非流形几何) | 模型出现零厚度悬边、三面共边或孤立破洞，烘焙/物理异常 | 拓扑硬门禁指标，目标严格为 0，避免法线反转与切缝报错 | `[3D管线]` |
| **Occluded Cavity / Inner Shell** (封闭内囊与杂壳) | AI 生成的衣服或头模内部残留看不见的双层内壁与碎面 | 通过内壳剔除与 Face-ID 外科删面清理，节省面数并防穿模 | `[3D管线]` |
| **Face-ID Surgical Culling** (视觉面号外科删面) | 在暗底线框或 10x10 网格图上精准定位并切掉多余废面 | 结合穿透选面、连通壳选择与平面直切 (bisect) 精确修模 | `[3D管线]` |
| **Pre-Weld Exchange Contract** (预焊接交换契约) | 重拓扑前后小饰件不飞散、薄片边缘不撕裂 | 交换高模前合并微距重合并校验逐壳覆盖与分离间隙 | `[3D管线]` |
| **UV Seam & Atlas Packing** (UV 切缝与图集排布) | 贴图展开无重叠、无拉伸变形，且关键部位占更大面积 | 通过 Smart/Hybrid/Conformal 切缝与共享图集高效排版 | `[3D管线]` |
| **UV Padding / Bleed** (UV 边缘扩边) | 镜头拉远缩小时接缝处不出现黑边或邻岛颜色串色 | 在 UV 岛外沿扩展 8-16px 像素颜色，对抗 Mipmap 采样渗色 | `[3D管线]` |
| **ORM Packed Map** (ORM 通道合并贴图) | 一张图同时携带环境遮蔽、粗糙度与金属度，省显存 | R=AO、G=Roughness、B=Metallic，glTF 2.0 标准 PBR 打包 | `[3D管线]` |
| **Zero-Tangent Repair** (GLB 零切线修补) | 导出的 GLB 在引擎里高光不再发黑或法线破碎 | 扫描并修补二进制 glTF 顶点中长度为 0 的切线向量 | `[3D管线]` |
| **Normal Bake Diagnostics** (四项法线烘焙诊断) | 快速区分黑边究竟是笼罩穿插、切缝硬边还是 UV 翻转 | 拆分检查射线距离、平滑组、UV 朝向与切线空间一致性 | `[3D管线]` |
| **Multi-View HD Retexturing** (多视角高清贴图反投) | 保留原四边面低模，仅重绘多视角柔光图再安全反投成 4K 贴图 | 锁轮廓重绘 + 遮挡安全投影 + 16px 扩边，避免改坏低模拓扑 | `[3D管线]` |
| **Smooth Cage Normal Transfer** (蛋壳法线转移) | 二次元头发大块面过渡柔顺，无生硬三角面棱角 | 用平滑代理笼体将法线方向平滑转移至发片网格 | `[3D管线]` |
| **Harmonic Skinning** (谐波场权重求解) | 衣服抬臂、跨步跟随身体自然变形，不拉丝不撕裂 | 通过体积拉普拉斯谐波场平滑插值骨骼蒙皮权重 | `[3D管线]` |
| **Rest Clearance Refit** (静息间隙重拟合) | 衣服贴合素体但保留均匀安全间距，静态先零穿模 | 在静息姿态下迭代外推穿插顶点并保持布料平滑连续 | `[3D管线]` |
| **BVH Layer Penetration Audit** (多层服装 BVH 穿透审计) | 自动标出外套、内裙、素体在极限动作下最深穿模点 (mm) | 构建 BVH 树逐姿态测量内外层法向穿透深度与 Top-K 热点 | `[3D管线]` |
| **VRMC_springBone 1.0** (VRM 弹簧骨物理) | 马尾、长发、裙摆与飘带在 VRM/Web 引擎中随动作自然摆动 | 在 GLB 扩展中注入弹簧骨链条、刚度、阻力与球/胶囊碰撞体 | `[3D管线]` |
| **GLB Exchange Readback Diff** (GLB 导出回读误差审计) | 量化对比源 .blend 与导出回读 .glb 的顶点漂移 (mm) 与翻边 | 处理 morph-proxy 节点，输出静息与动作态 P50/P95/P99/Max 误差 | `[3D管线]` |
| **GRE Locked-Rim Plane Refinement** (GRE 锁边平面精修) | 硬表面桌面、柜板彻底平整笔直，边界接缝却零漂移 | 锁定外围边界环顶点，仅将内部核心区投影至拟合平面并九项门禁验收 | `[3D管线]` |
| **Feature-Preserving Bilateral Denoising** (特征保护双边去噪) | 抹平 AI 硬表面高模凹凸噪点，同时保住锐利棱线与圆角 | 基于法向高度差与锐边权重的双边滤波，受步长与变形预算约束 | `[3D管线]` |
| **Idempotent Paid-Call Circuit Breaker** (付费接口幂等熔断守护) | 防止 AI 建模/生图接口反复报错空烧额度，断线可仅拉结果 | 提交先落盘 external_id，零自动重试，连续失败自动熔断交回人工 | `[3D管线]` |

---

## AI 调用速查指南

- **二次元角色三视图（Stage 1）**：`Orthogonal Turnaround Sheet, 40-deg Open A-Pose, Clean #FFFFFF background, Silhouette Detail, Soft Cel-Shading`
- **二次元服装 / 高清反投（Stage 4 / `uv-hd-retex`）**：`Texel Density, Sheen, Anisotropy, Ambient Occlusion, Normal Mapping, Fresnel Effect, UV Padding`
- **法线与硬表面质检（`uv-bake` / GRE）**：`Beveled Edges, Silhouette Detail, Specular Antialiasing, Mipmaps, Non-Manifold Geometry, Quad Topology`
- **人像电影感生图**：`Subsurface scattering, Hair strands, 85mm Depth of field and bokeh, ACES tone mapping, Film grain`
- **赛博朋克雨夜生图**：`Wetness and puddles, Ray-traced reflections, Volumetric fog, Emissive surfaces, Halation, Chromatic aberration`
- **自然大场景生图**：`Physically based sun and sky, Atmospheric scattering, Aerial perspective, God rays, Erosion, Foliage translucency`
