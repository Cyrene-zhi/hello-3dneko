# Hello 3DNeko · 社区可认领 PR 任务清单 (Community PR Roadmap)

> **1 Task = 1 Focused PR**｜本清单将当前 Hello 3DNeko 正在推进的社区共建任务拆分为彼此解耦、验收明确的单 PR 任务。  
> 无论你是擅长前端交互、Python 工程、MCP/Agent 协议、跨平台测试，还是深耕 Blender / 3D 几何算法，都可以直接挑选一项在 GitHub Issue 留言认领并提交 PR。  
> 提交规范、商业厂商集成政策与本地验收命令详见 [CONTRIBUTING.md](CONTRIBUTING.md)；示范 PR 可参考 **PR #4**。

---

## Level 1 · Good First Issues（上手快、独立清晰，适合首次贡献）

### [Task-01] Studio 阶段自定义编辑（`S1 / S2 / S3` 改名与新增/删除阶段） · [Issue #5](https://github.com/caishi490-pixel/hello-3dneko/issues/5)
- **领域**：前端 UI (`pipeline/studio_ui.html`) + 状态持久化 (`pipeline/studio_server.py`)
- **背景**：当前 Studio 顶部保持通用的 `S1 / S2 / S3` 空槽位以兼容角色、道具、硬表面等任意 3D 流程；下一步希望支持用户在界面里双击或点击按钮自定义每个阶段的名称与说明，并允许增删阶段。
- **涉及文件**：`pipeline/studio_ui.html`、`pipeline/studio_server.py`、`tests/test_studio.py`
- **验收标准**：
  - 支持新增/重命名/删除阶段并持久化至 `studio_state.json`；
  - 中英文界面文案同步，零外部 CDN 依赖；
  - 新增 `test_studio.py` 单元测试并通过全部洁净门禁。

### [Task-02] Linux & macOS 无头 Blender 探测与 Studio 实测适配 · [Issue #6](https://github.com/caishi490-pixel/hello-3dneko/issues/6)
- **领域**：跨平台兼容性 (`pipeline/config.py`, `pipeline/studio_server.py`, `README.md`)
- **背景**：当前 Studio 和 CLI 主要在 Windows + Blender 5.x 实测，需要社区开发者在 Linux（Ubuntu/Arch 等）与 macOS（Apple Silicon）上验证 Blender 路径探测、CLI Agent 探测与无头渲染表现。
- **涉及文件**：`pipeline/config.py`、`pipeline/studio_server.py`、`README.md`
- **验收标准**：
  - 修复 Linux/macOS 下的路径探测、子进程编码或可执行文件查找边界问题；
  - 补充至少 1 条跨平台路径/命令解析单元测试；
  - 在 PR 中附上实机运行的 `python -m unittest` 输出。

### [Task-03] Studio 内置一键触发 `triage` / `retopo` / `uv-bake` 快捷动作 · [Issue #7](https://github.com/caishi490-pixel/hello-3dneko/issues/7)
- **领域**：Python 后端 + Studio 面板 (`pipeline/studio_server.py`, `pipeline/studio_ui.html`)
- **背景**：目前 Studio 已打通无头 Blender 三视图实拍与拓扑指标；希望在侧栏或工具栏补充一键调度 `run_pipeline.py triage` / `retopo` / `uv-bake` 的受控任务按钮，并将进度实时推送到右侧 SSE 日志流。
- **涉及文件**：`pipeline/studio_server.py`、`pipeline/studio_ui.html`、`tests/test_studio.py`
- **验收标准**：
  - 严格通过 `subprocess` 调用 `run_pipeline.py`（不得在 `pipeline/` 导入 `bpy`）；
  - 支持任务中止（Cancel）与结果产物路径回显；
  - 通过全部单测与洁净门禁。

### [Task-04] 文档补完与双语上手示例（含纯道具 / 硬表面 3D 案例） · [Issue #8](https://github.com/caishi490-pixel/hello-3dneko/issues/8)
- **领域**：文档与教程 (`README.md`, `docs/`)
- **背景**：很多使用 Hello 3DNeko 的创作者并不是只做二次元角色，还会处理家具、武器道具、游戏硬表面资产。欢迎补充一个不依赖任何商业模型、纯开源几何体或程序化资产的端到端图文教程（中/英文）。
- **涉及文件**：`docs/`、`README.md`
- **验收标准**：
  - 全程不含任何本机盘符路径或私有模型文件；
  - 所有命令在本地可复现且通过 `test_repo_hygiene_no_private_paths_secrets_or_gpl_boundary_leak`。

---

## Level 2 · Medium（Studio / MCP / Agent 工程与稳定性）

### [Task-05] MCP 工具集扩展（暴露 `triage`、`retopo` 进度查询与视觉打点回写） · [Issue #9](https://github.com/caishi490-pixel/hello-3dneko/issues/9)
- **状态**：已完成（[PR #21](https://github.com/caishi490-pixel/hello-3dneko/pull/21)）。Studio MCP 从 5 个扩展到 13 个工具，支持异步任务、资产切换和视觉工单更新。
- **领域**：MCP JSON-RPC 2.0 (`pipeline/studio_server.py`, `pipeline/studio_mcp.py`)
- **原目标**：扩展原有 5 个 MCP 工具，让外部 Agent 可驱动验收流程。
- **涉及文件**：`pipeline/studio_server.py`、`pipeline/studio_mcp.py`、`tests/test_studio.py`
- **验收标准**：
  - 遵循 JSON-RPC 2.0 规范，兼容 `POST /mcp` 与 `studio-mcp` Stdio 桥；
  - 在 `tests/test_studio.py` 补齐新工具的端到端测试用例。

### [Task-06] BYOA Agent 适配器扩展（支持 Ollama / OpenAI-Compatible 本地模型与自定义 CLI 模板） · [Issue #10](https://github.com/caishi490-pixel/hello-3dneko/issues/10)
- **领域**：Agent 编排与探针 (`pipeline/studio_server.py`, `pipeline/studio_ui.html`)
- **背景**：目前内置探测 `Codex CLI`、`Claude Code CLI`、`Gemini CLI` 及自定义 CLI/MCP；希望增加纯本地免费模型（如 Ollama / LM Studio / OpenAI-compatible HTTP endpoint）的一键探针与握手延迟测速，让零订阅费用户也能完整体验 Studio。
- **涉及文件**：`pipeline/studio_server.py`、`pipeline/studio_ui.html`、`tests/test_studio.py`
- **验收标准**：
  - 保持纯 Python 标准库实现（零新增第三方 `pip` 依赖）；
  - 只读探针严禁读取或回传任何敏感密钥明文；
  - 支持实机发“你好”握手延迟测速。

### [Task-07] Studio 3D 视口增强（真实 `.glb` 网格预览 / 线框叠加切换） · [Issue #11](https://github.com/caishi490-pixel/hello-3dneko/issues/11)
- **领域**：轻量化前端图形 (`pipeline/studio_ui.html`, `blender_scripts/studio_preview_worker.py`)
- **背景**：当前 Studio 零 CDN 内置了轻量交互式 3D Canvas 与真实 Cycles 三视图 PNG；欢迎在不引入重型外部 CDN 的前提下，探索从无头 Blender 导出轻量化代理线框 JSON 给 Canvas 实时旋转查看，并支持正面/3/4/背面/线框快速对比。
- **涉及文件**：`blender_scripts/studio_preview_worker.py`、`pipeline/studio_ui.html`、`tests/test_studio.py`
- **验收标准**：
  - 零外部 CDN 依赖，离线直接打开可用；
  - 代理线框数据有顶点数上限保护（防大高模卡顿浏览器）。

---

## Level 3 · Deep 3D（Blender 几何 / UV / 权重 / 算法攻坚）

### [Task-08] 多层叠穿服装（内裙 + 束腰 + 外袍）层间防穿模间隙求解器 · [Issue #12](https://github.com/caishi490-pixel/hello-3dneko/issues/12)
- **前置已完成**：[PR #18](https://github.com/caishi490-pixel/hello-3dneko/pull/18) 新增 `blender_scripts/multi_layer_audit.py`，可审计多层接触与穿透；求解器与闭环接入仍待完成。
- **领域**：Blender 几何与绑骨 (`blender_scripts/cloth_rig_toolkit.py`, `blender_scripts/cloth_rig_validator.py`)
- **背景**：单件衣服与素体之间的静态穿透已有 `rest_clearance_refit` 闭环（见 PR #4），但多层叠穿时外层与内层在抬臂、跨步极限动作下仍容易互相穿透或袖口过度拉伸。
- **涉及文件**：`blender_scripts/cloth_rig_toolkit.py`、`blender_scripts/cloth_rig_validator.py`、`pipeline/cloth_rig_agent_loop.py`、`tests/`
- **验收标准**：
  - 支持传入多层碰撞壳体并测量层间最小/最大穿透（mm）；
  - 在合成夹层几何体上具备可复现的离线验证测试；
  - 严守 GPL / Apache 跨进程隔离边界。

### [Task-09] 头发重拓扑发束壳与头部碰撞适配通用化 · [Issue #13](https://github.com/caishi490-pixel/hello-3dneko/issues/13)
- **领域**：Blender 发束工艺 (`blender_scripts/hair_shell_extract.py`, `blender_scripts/hair_quad_rebuild.py`)
- **背景**：将发束控制点四边面重构进一步封装为参数化、无角色名称硬编码的通用头壳贴合与头皮底盖补齐管线，兼容任意风格化角色头模。
- **涉及文件**：`blender_scripts/hair_shell_extract.py`、`blender_scripts/hair_quad_rebuild.py`、`tests/test_p2_chords_hair.py`
- **验收标准**：
  - 零硬编码私有对象名；
  - 通过现有 `test_p2_chords_hair.py` 并补充新的边界测试。

### [Task-10] GRE 纯数学内核与可选 Rust 热循环基准测试扩充 · [Issue #14](https://github.com/caishi490-pixel/hello-3dneko/issues/14)
- **领域**：性能优化与数值测试 (`gre/`, `blender_scripts/hotloop_kernels.rs`, `tests/`)
- **背景**：为 `gre/` 与可选 Rust `hotloop_kernels.rs` 补充跨平台构建说明与更大规模网格（100k–500k 面）的性能回归基准，延续 PR #3 的内存与耗时优化工作。
- **涉及文件**：`blender_scripts/hotloop_kernels.rs`、`tests/test_p2_hotloops.py`、`gre/`
- **验收标准**：
  - 无 Rust 编译器环境下自动回退纯 Python/NumPy 不报错；
  - 附上优化前后耗时与峰值内存对比数据。

---

## 如何认领 / How to Claim a Task

1. 在 GitHub Issues 中打开对应任务（或点击 **New Issue → Community PR Task** 勾选任务编号）；
2. Fork 仓库并从 `main` 切出清晰的功能分支（例如 `feat/studio-custom-stages`）；
3. 完成后跑通 [CONTRIBUTING.md](CONTRIBUTING.md) 中的验收命令并提交 Pull Request，我们会在评论区认真 Code Review 并合入鸣谢！
