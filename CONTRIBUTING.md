# Contributing to Hello 3DNeko / 公益开源贡献指南

Hello 3DNeko is a **non-profit, community-driven public-interest open-source project** dedicated to lowering the technical barrier of 3D mesh cleanup, quad retopology, UV baking, cloth rigging, and AI-Agent-assisted 3D workflows for indie creators, students, and hobbyists.

**Hello 3DNeko 是一个面向独立创作者、学生与 3D 爱好者的非营利公益开源项目**。我们致力于用免费、离线、可审计的开源工具链（无头 Blender + 确定性几何引擎 + BYOA Agent/MCP 工作台），把繁琐痛苦的 3D 清理、重拓扑、烘焙、绑骨与质检工作做成任何人都能零锁定使用的公共底座。

Every contribution—code, Blender geometry scripts, UI polish, cross-platform testing, documentation, or bug reports—helps the community directly.

---

## 1. Where to Start / 从哪里开始认领任务？

1. Browse **[COMMUNITY_TASKS.md](COMMUNITY_TASKS.md)** to pick a well-scoped **1-PR-per-task** item (labeled `Good First Issue`, `Medium`, or `Deep 3D`).
2. Check our reference example PR (**PR #4**: `feat(cloth-rig): staged chord budgets, rest penetration gate & rest_clearance_refit strategy`) to see expected PR scope, tests, and license-boundary hygiene.
3. Comment on the corresponding Issue (or open a new one using the `PR Task` template) so volunteers do not duplicate effort.

---

## 2. Local Setup / 本地开发环境搭建

Prerequisites: **Python >= 3.10** and **Blender 4.x / 5.x**.

```bash
git clone https://github.com/caishi490-pixel/hello-3dneko.git
cd hello-3dneko
pip install -e .
```

If Blender is not on your `PATH`, point `HELLO_3DNEKO_BLENDER_EXE` to your Blender executable in the same shell:

```powershell
# Windows PowerShell
$env:HELLO_3DNEKO_BLENDER_EXE = '<path-to-blender>\blender.exe'
```

```bash
# Linux / macOS
export HELLO_3DNEKO_BLENDER_EXE='/path/to/blender'
```

Verify Blender discovery (without launching GUI):

```bash
python -c "from pipeline.config import DEFAULT_BLENDER_EXE, require_blender; print(require_blender(DEFAULT_BLENDER_EXE))"
```

Launch the local Studio workbench for UI / MCP development:

```bash
python run_pipeline.py studio --open
```

---

## 3. Non-Negotiable Engineering Guardrails / 两条工程红线

Before opening a PR, make sure your changes respect both automated gates:

### A. Strict Apache-2.0 / MIT <-> GPL-3.0 Process Boundary（双许可跨进程边界）
- **Orchestrator & Pure Math Core (`run_pipeline.py`, `pipeline/`, `gre/` pure math modules, `tests/`)** are licensed under **Apache-2.0**.
  - **NEVER import `bpy`, `bmesh`, `mathutils`, `pymeshlab`, or `curiomesh`** in these modules.
- **Blender & PyMeshLab Workers (`blender_scripts/`, `gpl_workers/`, `gre/blender_io.py`, `gre/pipeline_worker.py`, `gre/*_cli.py`)** are licensed under **GPL-3.0-or-later** and are invoked strictly across a subprocess boundary using standard JSON/OBJ/GLB/PNG exchange files.

### B. Open-Source Hygiene Gate（开源洁净门禁）
- **Zero hardcoded OS drive paths** (no Windows drive-letter paths like `drive:\...` even inside docs or comments).
- **Zero private assets, secrets, tokens, or personal binaries** (`.blend`, `.glb`, `.dll`, `.env`, API keys must never be committed).
- **Zero third-party web CDN dependencies** inside `pipeline/studio_ui.html` so `run_pipeline.py studio` always runs cleanly offline.

---

## 4. Verification Before Opening a PR / 提交 PR 前必跑验证

Run the core smoke, hygiene, Studio, and compile checks:

```bash
python -m unittest tests.test_studio tests.test_cloth_rig_clearance tests.test_pipeline_smoke.PipelineSmokeTests.test_repo_hygiene_no_private_paths_secrets_or_gpl_boundary_leak tests.test_pipeline_smoke.PipelineSmokeTests.test_blender_scripts_compile_cleanly -v
```

If you modified `gre/` or Blender-side algorithms, also run the GRE suite using Blender's bundled Python:

```bash
"<path-to-blender-python>" -m unittest discover -s tests -p "test_gre_*.py" -v
```

---

## 5. Pull Request Guidelines / PR 提交规范

- **Keep PRs focused**: Prefer **one PR per task / concern** (e.g., one UI feature, one cross-platform fix, or one geometry improvement) so reviews stay fast and clear.
- **Branch naming**: `feat/<short-name>`, `fix/<short-name>`, `docs/<short-name>`, `perf/<short-name>`, or `test/<short-name>`.
- **Include proof of verification**: Paste exact test commands and outcomes (plus before/after screenshots if you touched `pipeline/studio_ui.html` or rendering).
- **Use bilingual summaries when possible**: Short Chinese + English bullet points help both local and international contributors follow along.

Thank you for helping build free, open, creator-friendly 3D tooling!
