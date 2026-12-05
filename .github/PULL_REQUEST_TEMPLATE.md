## Summary / 变更摘要

<!-- Briefly describe what this PR does and which task/issue it addresses (e.g., Closes #12 / Task-01). -->

## Key Changes / 核心改动

- 
- 

## Verification / 本地验收记录

Please paste the test commands you ran and their results:

```bash
python -m unittest tests.test_studio tests.test_cloth_rig_clearance tests.test_pipeline_smoke.PipelineSmokeTests.test_repo_hygiene_no_private_paths_secrets_or_gpl_boundary_leak tests.test_pipeline_smoke.PipelineSmokeTests.test_blender_scripts_compile_cleanly -v
```

- [ ] All relevant unit tests pass locally / 相关单元测试已全部通过
- [ ] Repo hygiene gate passes (no personal paths, no secrets, no binary `.blend`/`.glb`/`.dll`) / 开源洁净门禁通过
- [ ] License boundary respected (`run_pipeline.py`, `pipeline/`, `gre/` pure math modules do NOT import `bpy` / `bmesh` / `mathutils` / `pymeshlab`) / 严守双许可跨进程边界
- [ ] If UI or rendering changed, before/after screenshots are attached / 若涉及界面或渲染，已附前后对比图
