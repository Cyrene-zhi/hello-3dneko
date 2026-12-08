"""Built-in Skill-driven repair capability nodes for Hello 3DNeko Studio.

Maps every proven repository pipeline capability (triage, closed-loop retopo,
visual surgical culling, UV bake & exchange overlap repair, HD UV retexture
reprojection, stylized hair rebuild, cloth rigging & multi-layer audit, hard-
surface GRE refinement, and VRMC_springBone / GLB tangent packaging) to its
authoritative Markdown runbook under ``skills/hello-3dneko-pipeline/``.

Pure stdlib (Apache-2.0) — never imports Blender/GPL modules.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.config import REPO_ROOT

SKILLS_ROOT = (REPO_ROOT / "skills" / "hello-3dneko-pipeline").resolve()


SKILL_NODE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "skill_triage",
        "code": "S-TRI",
        "category": "diagnose",
        "accent": "#38bdf8",
        "name_zh": "资产分诊与路由",
        "name_en": "Asset Triage & Routing",
        "summary_zh": "先扫描各部件面数/非流形/后端能力，生成 asset_profile.json 并选定修复路线",
        "summary_en": "Profile mesh parts, non-manifold counts, and local backends into asset_profile.json",
        "cli_template": 'python run_pipeline.py triage --input "{asset}" --out "{out_dir}"',
        "skill_files": [
            "SKILL.md",
            "references/adaptive-triage-and-routing.md",
        ],
        "recommended_stage": "s2_mesh",
        "inputs": [
            {"id": "in_0", "label": "Raw Mesh", "dtype": "mesh"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Profile JSON", "dtype": "report"},
            {"id": "out_1", "label": "Routed Mesh", "dtype": "mesh"},
        ],
        "connect_from": ("n_blender", "out_0"),
        "connect_to": ("n_pin", "in_0"),
        "gates_zh": "先读 asset_profile.json，严格遵守 recommended_route 与 forbidden_routes",
        "gates_en": "Read asset_profile.json first; honor recommended_route and forbidden_routes",
    },
    {
        "id": "skill_retopo",
        "code": "S-RET",
        "category": "geometry",
        "accent": "#6366f1",
        "name_zh": "闭环四边面重拓扑",
        "name_en": "Closed-Loop Quad Retopo",
        "summary_zh": "6 支柱拓扑自检 + 自动迭代重拓扑 + 零非流形修复，失败自动回滚切换策略",
        "summary_en": "6-pillar topology gate + autonomous quad retopology with rollback on gate failure",
        "cli_template": 'python run_pipeline.py retopo --input "{asset}" --out "{out_dir}"',
        "skill_files": [
            "SKILL.md",
            "references/closed-loop-retopology.md",
        ],
        "recommended_stage": "s2_mesh",
        "inputs": [
            {"id": "in_0", "label": "Dirty Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "Pin Tickets", "dtype": "ticket"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Quad Mesh", "dtype": "mesh"},
            {"id": "out_1", "label": "Scorecard", "dtype": "report"},
        ],
        "connect_from": ("n_blender", "out_1"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "四边面率高、0 非流形边、保持各壳层间隙贯通与轮廓覆盖",
        "gates_en": "High quad ratio, 0 non-manifold edges, preserve gap rays & shell coverage",
    },
    {
        "id": "skill_visual_cull",
        "code": "S-CUL",
        "category": "geometry",
        "accent": "#f43f5e",
        "name_zh": "视觉假腿袋外科切除",
        "name_en": "Visual Surgical Cull & Surgeon",
        "summary_zh": "Face-ID 视觉点选 + 封闭内胆自动预览剔除 + Edit-Mode 手术刀切假腿袋与冗余面",
        "summary_en": "Face-ID surgical culling, auto-interior pocket removal, and Edit-Mode mesh surgery",
        "cli_template": 'python run_pipeline.py visual-cull --mode preview --input "{asset}" --out "{out_dir}" --auto-interior',
        "skill_files": [
            "SKILL.md",
            "references/visual-surgical-cull-sop.md",
        ],
        "recommended_stage": "s2_mesh",
        "inputs": [
            {"id": "in_0", "label": "Raw Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "Pin / Picks", "dtype": "ticket"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Culled Mesh", "dtype": "mesh"},
            {"id": "out_1", "label": "Wireframe QA", "dtype": "image"},
        ],
        "connect_from": ("n_pin", "out_0"),
        "connect_to": ("n_blender", "in_1"),
        "gates_zh": "必须先 preview 再 apply，确认线框无误切外表面后再进入重拓扑",
        "gates_en": "Always preview before apply; verify wireframe integrity before retopology",
    },
    {
        "id": "skill_uv_bake",
        "code": "S-UVB",
        "category": "uv_texture",
        "accent": "#06b6d4",
        "name_zh": "UV 烘焙与重叠清零",
        "name_en": "UV Bake & Overlap Repair",
        "summary_zh": "图集保真 UV 重叠清零 (--repair-uv-exchange) + Normal/AO/BaseColor/ORM 自动烘焙",
        "summary_en": "Atlas-preserving UV overlap repair (--repair-uv-exchange) and PBR/ORM map baking",
        "cli_template": 'python run_pipeline.py uv-bake --low "{asset}" --out "{out_dir}" --repair-uv-exchange',
        "skill_files": [
            "SKILL.md",
            "references/uv-bake-and-hd-retex-sop.md",
        ],
        "recommended_stage": "s3_tex",
        "inputs": [
            {"id": "in_0", "label": "Low Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "High Ref", "dtype": "mesh"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Baked Atlas", "dtype": "mesh"},
            {"id": "out_1", "label": "UV QA", "dtype": "report"},
        ],
        "connect_from": ("n_blender", "out_1"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "UV 重叠率归零、检查有效射线命中率与零切线修复",
        "gates_en": "Zero UV overlap, verify valid bake ray hits and zero-tangent repair",
    },
    {
        "id": "skill_uv_hd_retex",
        "code": "S-RTX",
        "category": "uv_texture",
        "accent": "#ec4899",
        "name_zh": "UV 高清重绘反投 (HD Retex)",
        "name_en": "UV HD Retexture & Reprojection",
        "summary_zh": "固定机位实拍 -> AI 局部高清重绘 -> 多视角反投回烘焙贴图，专治糊眼、花脸与残渍",
        "summary_en": "Fixed-camera capture -> AI HD repaint -> multi-view reprojection into clean UV atlas",
        "cli_template": 'python run_pipeline.py uv-hd-retex prepare --input "{asset}" --out "{out_dir}"',
        "skill_files": [
            "SKILL.md",
            "references/uv-bake-and-hd-retex-sop.md",
            "references/rendering-and-graphics-glossary.md",
        ],
        "recommended_stage": "s3_tex",
        "inputs": [
            {"id": "in_0", "label": "Textured Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "Pin Regions", "dtype": "ticket"},
        ],
        "outputs": [
            {"id": "out_0", "label": "HD Atlas Mesh", "dtype": "mesh"},
            {"id": "out_1", "label": "Before/After", "dtype": "image"},
        ],
        "connect_from": ("n_pin", "out_0"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "严格固定相机参数与对齐基准，反投后无接缝错位与重影",
        "gates_en": "Lock camera intrinsics & alignment; verify seamless zero-ghost reprojection",
    },
    {
        "id": "skill_hair_rebuild",
        "code": "S-HAR",
        "category": "character",
        "accent": "#a855f7",
        "name_zh": "二次元头发重建与工坊",
        "name_en": "Anime Hair Rebuild & Craft",
        "summary_zh": "90 束独立新月四边面发片重建 + 发帽封暗缝 + Smooth Cage 法线 + Toon 双光环图集",
        "summary_en": "Quad crescent hair strand rebuild, scalp cap sealing, Smooth Cage normals & Toon halo atlas",
        "cli_template": 'python run_pipeline.py hair-rebuild --input "{asset}" --out "{out_dir}"',
        "skill_files": [
            "SKILL.md",
            "references/hair-and-cloth-rig-sop.md",
        ],
        "recommended_stage": "s2_mesh",
        "inputs": [
            {"id": "in_0", "label": "Hair Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "Head Ref", "dtype": "mesh"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Quad Hair", "dtype": "mesh"},
            {"id": "out_1", "label": "5-View QA", "dtype": "image"},
        ],
        "connect_from": ("n_blender", "out_1"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "100% 四边面、0 非流形边、发顶无露头皮、保留通透赛璐璐渐变不过曝",
        "gates_en": "100% quads, 0 non-manifold, scalp sealed, crisp Toon gradient without blowout",
    },
    {
        "id": "skill_cloth_rig",
        "code": "S-CLT",
        "category": "rigging",
        "accent": "#f59e0b",
        "name_zh": "服装绑定与多层穿插审计",
        "name_en": "Cloth Rigging & Layer Audit",
        "summary_zh": "rest_clearance_refit 贴合 + 权重传递 + 4 姿态压测 + 多层叠穿 BVH 穿插审计",
        "summary_en": "Garment fitting, weight transfer, 4-pose stress test & multi-layer BVH contact audit",
        "cli_template": 'python run_pipeline.py cloth-rig --garment "{asset}" --out "{out_dir}"',
        "skill_files": [
            "SKILL.md",
            "references/hair-and-cloth-rig-sop.md",
        ],
        "recommended_stage": "s4_qc",
        "inputs": [
            {"id": "in_0", "label": "Garment Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "Base Rig", "dtype": "mesh"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Rigged Cloth", "dtype": "mesh"},
            {"id": "out_1", "label": "Pose Audit", "dtype": "report"},
        ],
        "connect_from": ("n_blender", "out_1"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "静止穿插 <= 2mm、四姿态穿插 <= 14mm、拉伸 <= 3.4x、多层互穿 <= 8mm",
        "gates_en": "Rest penetration <= 2mm, 4-pose <= 14mm, stretch <= 3.4x, inter-layer <= 8mm",
    },
    {
        "id": "skill_gre_hardsurface",
        "code": "S-GRE",
        "category": "geometry",
        "accent": "#14b8a6",
        "name_zh": "硬表面 GRE 拓扑精修",
        "name_en": "Hard-Surface GRE Refinement",
        "summary_zh": "保持现有拓扑前提下执行平面投影、几何关系约束、双边法线去噪与严格 QA 事务回滚",
        "summary_en": "Topology-preserving planar projection, relation solve, bilateral denoise & strict QA gate",
        "cli_template": 'python -m gre.cli --help  # See hard-surface-and-gre-sop.md',
        "skill_files": [
            "SKILL.md",
            "references/hard-surface-and-gre-sop.md",
        ],
        "recommended_stage": "s2_mesh",
        "inputs": [
            {"id": "in_0", "label": "Hard Mesh", "dtype": "mesh"},
            {"id": "in_1", "label": "Locks / Pins", "dtype": "ticket"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Refined Mesh", "dtype": "mesh"},
            {"id": "out_1", "label": "GRE QA", "dtype": "report"},
        ],
        "connect_from": ("n_blender", "out_1"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "零翻转、零自穿插、锁定边界不动、UV 拉伸严格在预算内",
        "gates_en": "Zero face flips, zero self-intersections, locked rims intact, bounded UV stretch",
    },
    {
        "id": "skill_springbone_glb",
        "code": "S-VRM",
        "category": "export",
        "accent": "#10b981",
        "name_zh": "SpringBone 物理骨 & GLB 审计",
        "name_en": "SpringBone Physics & GLB Export QA",
        "summary_zh": "纯 Python 注入 VRMC_springBone 1.0 骨链与碰撞体 + 零切线修复 + .blend/.glb 漂移回读",
        "summary_en": "Pure-Python VRMC_springBone 1.0 chains & colliders, zero-tangent repair & GLB diff audit",
        "cli_template": 'python run_pipeline.py pack-spring-bone --input "{asset}" --inspect-only',
        "skill_files": [
            "SKILL.md",
            "references/blender-rodin-pitfalls.md",
        ],
        "recommended_stage": "s4_qc",
        "inputs": [
            {"id": "in_0", "label": "Rigged GLB", "dtype": "mesh"},
            {"id": "in_1", "label": "Spring Spec", "dtype": "json"},
        ],
        "outputs": [
            {"id": "out_0", "label": "Engine GLB/VRM", "dtype": "mesh"},
            {"id": "out_1", "label": "Exchange Audit", "dtype": "report"},
        ],
        "connect_from": ("n_blender", "out_1"),
        "connect_to": ("n_gate", "in_0"),
        "gates_zh": "junk_objects == []、0 零切线、SpringBone 骨链与碰撞体回读完整、无导出几何漂移",
        "gates_en": "junk_objects == [], 0 zero-tangents, valid SpringBone chains & colliders, zero export drift",
    },
)

SKILL_NODE_MAP: dict[str, dict[str, Any]] = {item["id"]: item for item in SKILL_NODE_CATALOG}


def _safe_skill_file(rel_path: str) -> Path:
    cleaned = str(rel_path or "").strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in cleaned.split("/"):
        raise ValueError(f"Invalid skill relative path: {rel_path}")
    target = (SKILLS_ROOT / cleaned).resolve()
    if target != SKILLS_ROOT and SKILLS_ROOT not in target.parents:
        raise ValueError(f"Skill path escapes skills root: {rel_path}")
    return target


def list_skill_nodes() -> list[dict[str, Any]]:
    """Return metadata for all built-in Skill-driven repair capability nodes."""
    out: list[dict[str, Any]] = []
    for item in SKILL_NODE_CATALOG:
        files_meta = []
        all_ok = True
        for rel in item["skill_files"]:
            fp = _safe_skill_file(rel)
            exists = fp.is_file()
            if not exists:
                all_ok = False
            files_meta.append({
                "rel_path": f"skills/hello-3dneko-pipeline/{rel}",
                "short_name": Path(rel).name,
                "exists": exists,
                "bytes": fp.stat().st_size if exists else 0,
            })
        out.append({
            **item,
            "available": all_ok,
            "skill_docs": files_meta,
        })
    return out


def read_skill_document(skill_id: str, *, max_chars: int = 18000) -> dict[str, Any]:
    """Read authoritative Markdown skill files bound to a capability node."""
    sid = str(skill_id or "").strip()
    spec = SKILL_NODE_MAP.get(sid)
    if spec is None:
        raise KeyError(f"Unknown skill node: {sid}")

    docs: list[dict[str, Any]] = []
    budget = max(1000, min(int(max_chars), 64000))
    used = 0
    for rel in spec["skill_files"]:
        fp = _safe_skill_file(rel)
        if not fp.is_file():
            docs.append({
                "rel_path": f"skills/hello-3dneko-pipeline/{rel}",
                "short_name": Path(rel).name,
                "exists": False,
                "truncated": False,
                "content": "",
            })
            continue
        raw = fp.read_text(encoding="utf-8", errors="replace")
        remaining = max(0, budget - used)
        truncated = len(raw) > remaining
        snippet = raw[:remaining]
        used += len(snippet)
        docs.append({
            "rel_path": f"skills/hello-3dneko-pipeline/{rel}",
            "short_name": Path(rel).name,
            "exists": True,
            "truncated": truncated,
            "content": snippet,
        })

    return {
        "skill": {
            "id": spec["id"],
            "code": spec["code"],
            "category": spec["category"],
            "accent": spec["accent"],
            "name_zh": spec["name_zh"],
            "name_en": spec["name_en"],
            "summary_zh": spec["summary_zh"],
            "summary_en": spec["summary_en"],
            "cli_template": spec["cli_template"],
            "gates_zh": spec["gates_zh"],
            "gates_en": spec["gates_en"],
        },
        "documents": docs,
    }


def build_skill_repair_instruction(
    skill_id: str,
    *,
    asset_path: str = "",
    out_dir: str = "outputs/skill_repair",
    custom_note: str = "",
    inline_excerpt_chars: int = 2400,
) -> dict[str, Any]:
    """Compose a structured instruction forcing the selected Agent to read the bound Skill before repairing."""
    doc_bundle = read_skill_document(skill_id, max_chars=max(4000, inline_excerpt_chars * 2))
    skill = doc_bundle["skill"]
    docs = doc_bundle["documents"]

    target_asset = str(asset_path or "").strip() or "<current_stage_asset.glb>"
    target_out = str(out_dir or "").strip() or "outputs/skill_repair"
    cli_example = str(skill["cli_template"]).format(asset=target_asset, out_dir=target_out)

    lines: list[str] = [
        f"[Skill-Driven Model Repair Node: {skill['code']} · {skill['name_en']} / {skill['name_zh']}]",
        "",
        "MANDATORY FIRST STEP — Read these repository Skill documents in full before editing or running repairs:",
    ]
    for d in docs:
        lines.append(f"- `{d['rel_path']}`")

    lines.extend([
        "",
        f"Target Asset: {target_asset}",
        f"Reference CLI Command: `{cli_example}`",
        f"Acceptance Gate: {skill['gates_en']} ({skill['gates_zh']})",
        "",
        "Execution Rules:",
        "1. Follow the Skill SOP strictly; do not guess flags or bypass quality gates.",
        "2. Respect the Apache-2.0 / GPL cross-process boundary (keep Blender work inside headless workers).",
        "3. After repair, re-render via headless Blender or Studio MCP (`studio_trigger_blender_preview`) and report quantitative before/after metrics.",
    ])

    if custom_note.strip():
        lines.extend(["", "User / Node Focus:", custom_note.strip()])

    # Include concise authoritative SOP excerpt so even stateless/manual agents get immediate context
    primary_doc = next((d for d in reversed(docs) if d["exists"] and d["content"].strip()), None)
    if primary_doc and inline_excerpt_chars > 0:
        excerpt = primary_doc["content"].strip()[:inline_excerpt_chars]
        lines.extend([
            "",
            f"--- Excerpt from `{primary_doc['rel_path']}` ---",
            excerpt,
        ])
        if len(primary_doc["content"]) > inline_excerpt_chars:
            lines.append("... (read the full Markdown file above before executing)")

    return {
        "skill": skill,
        "cli_example": cli_example,
        "skill_files": [d["rel_path"] for d in docs],
        "instruction": "\n".join(lines),
    }
