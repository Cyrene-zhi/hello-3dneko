# Contributing to Hello 3DNeko / 社区贡献指南与商业厂商政策

Hello 3DNeko is an **independent open-source project** created and maintained by **GuanXuanCS (`@caishi490-pixel`, [helloneko.cn](https://helloneko.cn))** to provide a deterministic, offline-capable 3D mesh cleanup, quad retopology, UV baking, cloth rigging, and multi-Agent / MCP 3D pipeline.

**Hello 3DNeko 是由独立开发者 GuanXuanCS (`@caishi490-pixel`) 原创并维护的开源项目**。我们致力于用离线、可控、可审计的工程工具链（无头 Blender + 确定性几何引擎 + BYOA Agent/MCP 工作台），把繁琐的 3D 清理、重拓扑、烘焙、绑骨与质检做成高可靠性的生产级底座。

Every neutral technical contribution—code, Blender geometry scripts, UI polish, cross-platform testing, documentation, or bug reports—is genuinely appreciated and credited in the repository.

---

## Commercial Vendor & API Integration Policy / 商业厂商与付费 API 集成政策

Hello 3DNeko is **not** a free promotional channel for commercial platforms. Please read the following rules carefully before opening a vendor-related PR or distributing a fork:

1. **No Unsolicited Promotional or Bot-Generated Vendor PRs（拒绝未经沟通的商业导流 PR）**
   - We do **not** accept unsolicited Pull Requests submitted by commercial API vendors, corporate contribution orgs, or automated coding bots whose primary purpose is to add promotional links, showcase commercial model catalogs, or drive paid API traffic through `README.md` or default pipelines.
   - Any vendor-sponsored integration PR opened without prior coordination with the maintainer may be closed without merge.
2. **Official Vendor Integration, Sponsorship & Co-Marketing（官方厂商集成、赞助与联合曝光）**
   - Commercial 3D / AI platforms seeking official provider integration, recommended placement in `README.md` / Studio / [helloneko.cn](https://helloneko.cn), co-authored showcase credit, or ongoing maintenance should contact the creator directly at **`caishi490@gmail.com`**.
   - Standard collaboration options include **project sponsorship, official testing API credits, co-credited community/social showcase, or commercial engineering engagement**.
3. **Mandatory Attribution for Forks & Derivatives（Fork 与衍生项目强制署名）**
   - Any company, organization, or individual redistributing, hosting, or building derivative workflows on top of Hello 3DNeko **must comply with `LICENSE` and retain the root [`NOTICE`](NOTICE) file** (Apache-2.0 Section 4(d)), clearly crediting **GuanXuanCS (`@caishi490-pixel`)** and linking back to `https://github.com/caishi490-pixel/hello-3dneko` and `https://helloneko.cn`.
   - Do not obscure original authorship or imply endorsement by GuanXuanCS.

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
- **Zero third-party web CDN dependencies** inside `frontend/` so `run_pipeline.py studio` always runs cleanly offline.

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
- **Include proof of verification**: Paste exact test commands and outcomes (plus before/after screenshots if you touched `frontend/` or rendering).
- **Use bilingual summaries when possible**: Short Chinese + English bullet points help both local and international contributors follow along.

For hiring, sponsorship, or commercial collaboration inquiries, contact **GuanXuanCS** directly at **`caishi490@gmail.com`**. Thank you for helping build high-craft, creator-friendly 3D tooling!
