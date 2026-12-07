# Rendering and graphics glossary / 图形与渲染速查

这是 3DNeko 项目精简速查版；完整的 125 项图形学、视觉渲染与 3D 拓扑工艺术语总表见 [GRAPHICS_AND_3D_GLOSSARY.md](../../../docs/GRAPHICS_AND_3D_GLOSSARY.md)（也可在 Studio 中通过快捷键 `K` 或 MCP 工具 `studio_search_glossary` 按需检索）。用词描述可观察的画面与可验证的交付，不把图像提示词当作已完成的材质配置。

| 术语 | 在 3DNeko 中怎么用 |
| --- | --- |
| **Texel Density（纹素密度）** | 以 px/m 比较部件在 UV 图集里的有效分辨率。优先检查脸、刺绣和小配件；有意加权时记录区域，而不是一律放大。 |
| **Roughness（粗糙度）** | 控制反射的散射范围。提高粗糙度通常会让高光更宽、更软，不等于改暗 Base Color。 |
| **Metalness（金属度）** | 区分金属与电介质。金属扣和布料分别检查，避免金属通道从饰件漏进布面。 |
| **Sheen（织物绒光）** | 用掠射角的柔亮层表达织物纤维；区别于润湿或塑料状镜面高光。 |
| **Anisotropy（各向异性）** | 沿纤维或拉丝方向拉长高光；核对切线方向是否与织纹一致。 |
| **Ambient Occlusion（环境光遮蔽）** | 表达缝隙和贴合处遮挡；单独验收 AO，不把它无条件烘死进颜色图。 |
| **Normal Mapping（法线贴图）** | 改动着色法线，不改变网格轮廓。验证 UV 缝、切线与目标引擎的法线通道约定。 |
| **Fresnel Effect（菲涅耳效应）** | 多数材质在掠射角的反射更明显。验收多视角，而不只看一张正面图。 |
| **ACES Tone Mapping（ACES 色调映射）** | 属于显示变换，不是材质属性。对照图固定曝光和显示配置；实际用 AgX 或其他变换时，报告真实配置。 |
| **Beveled Edges（倒角边缘）** | 薄倒角可形成稳定边缘高光。先确定尺寸，再决定是否需要真实几何，别用法线图冒充轮廓修复。 |
| **Silhouette Detail（轮廓细节）** | 用正面、侧面和目标距离检查网格外形，区分实际轮廓与只在贴图中存在的细节。 |
| **Specular Antialiasing（高光抗锯齿）** | 抑制高频法线/粗糙度造成的远距高光闪烁。用镜头运动对照，不仅看静帧。 |
| **Mipmaps（多级渐远纹理）** | 缩远时采样低分辨率纹理。逐级检查 UV 边缘扩边，防止邻岛颜色串入。 |

## AI 调用速查指南

- **二次元服装／高清反投（Stage 4、`uv-hd-retex`）**：先锁轮廓和机位，再描述 Texel Density、Sheen、Anisotropy、Ambient Occlusion、Normal Mapping 与 Fresnel Effect。需要对比时锁定色调映射和曝光，不在反投过程中改变几何或 UV。
- **法线与硬表面质检（`uv-bake`、GRE）**：检查 Beveled Edges、Silhouette Detail、Specular Antialiasing 与 Mipmaps。先核对轮廓和法线，再用移动镜头检查闪烁、UV 缝和串色。
