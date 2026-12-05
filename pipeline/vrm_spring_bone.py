"""Generic pure-Python VRMC_springBone 1.0 injector & inspector for GLB 2.0 assets.

Apache-2.0 licensed, zero Blender/bpy dependencies.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .glb_postprocess import _CHUNK, _HEADER, _read_glb, repair_zero_tangents


def _write_glb_json_chunk(source: Path, destination: Path, document: dict[str, Any], rest_chunks: list[tuple[bytes, bytes]]) -> None:
    meta = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    meta += b" " * (-len(meta) % 4)
    payload = b"".join(_CHUNK.pack(len(blob), kind) + blob for kind, blob in [(b"JSON", meta), *rest_chunks])
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(destination.suffix + ".pending")
    tmp.write_bytes(_HEADER.pack(b"glTF", 2, _HEADER.size + len(payload)) + payload)
    tmp.replace(destination)


def _resolve_node_index(ref: str | int, by_name: dict[str, int], node_count: int, label: str) -> int:
    if isinstance(ref, int):
        if 0 <= ref < node_count:
            return ref
        raise ValueError(f"{label}: node index {ref} out of range (0..{node_count - 1})")
    if isinstance(ref, str) and ref in by_name:
        return by_name[ref]
    raise ValueError(f"{label}: unknown node {ref!r}")


def _validate_collider_shape(shape: dict[str, Any], idx: int) -> dict[str, Any]:
    if not isinstance(shape, dict) or len(shape) != 1:
        raise ValueError(f"colliders[{idx}].shape must define exactly one of 'sphere' or 'capsule'")
    if "sphere" in shape:
        sp = shape["sphere"]
        offset = [float(v) for v in sp.get("offset", [0.0, 0.0, 0.0])]
        if len(offset) != 3:
            raise ValueError(f"colliders[{idx}].shape.sphere.offset must have 3 floats")
        radius = float(sp["radius"])
        if radius <= 0.0:
            raise ValueError(f"colliders[{idx}].shape.sphere.radius must be > 0")
        return {"sphere": {"offset": offset, "radius": radius}}
    if "capsule" in shape:
        cap = shape["capsule"]
        offset = [float(v) for v in cap.get("offset", [0.0, 0.0, 0.0])]
        tail = [float(v) for v in cap.get("tail", [0.0, 0.0, 0.0])]
        if len(offset) != 3 or len(tail) != 3:
            raise ValueError(f"colliders[{idx}].shape.capsule offset/tail must each have 3 floats")
        radius = float(cap["radius"])
        if radius <= 0.0:
            raise ValueError(f"colliders[{idx}].shape.capsule.radius must be > 0")
        return {"capsule": {"offset": offset, "tail": tail, "radius": radius}}
    raise ValueError(f"colliders[{idx}].shape must be 'sphere' or 'capsule'")


def inspect_vrm_spring_bones(glb_path: str | Path) -> dict[str, Any]:
    """Inspect a GLB 2.0 file's VRMC_springBone extension and structural metadata."""
    path = Path(glb_path)
    chunks = _read_glb(path)
    doc = json.loads(chunks[0][1])
    nodes = doc.get("nodes", [])
    ext = doc.get("extensions", {}).get("VRMC_springBone")
    mesh_nodes = [n for n in nodes if "mesh" in n]
    images = doc.get("images", [])
    animations = doc.get("animations", [])
    springs = ext.get("springs", []) if isinstance(ext, dict) else []
    colliders = ext.get("colliders", []) if isinstance(ext, dict) else []
    collider_groups = ext.get("colliderGroups", []) if isinstance(ext, dict) else []

    chain_summary = {}
    for sp in springs:
        cname = sp.get("name", "")
        chain_summary[cname] = [
            nodes[j["node"]].get("name", str(j["node"]))
            for j in sp.get("joints", [])
            if isinstance(j.get("node"), int) and 0 <= j["node"] < len(nodes)
        ]

    return {
        "file": path.name,
        "has_vrmc_spring_bone": ext is not None,
        "spec_version": ext.get("specVersion") if isinstance(ext, dict) else None,
        "chain_count": len(springs),
        "joint_count": sum(len(sp.get("joints", [])) for sp in springs),
        "collider_count": len(colliders),
        "collider_group_count": len(collider_groups),
        "spring_chains": chain_summary,
        "node_count": len(nodes),
        "meshes": [n.get("name", f"mesh_{n['mesh']}") for n in mesh_nodes],
        "skins_used": len({n["skin"] for n in mesh_nodes if "skin" in n}),
        "images_total": len(images),
        "images_embedded": sum(1 for img in images if "bufferView" in img),
        "animations": [a.get("name", f"anim_{i}") for i, a in enumerate(animations)],
        "extensions_used": list(doc.get("extensionsUsed", [])),
    }


def inject_vrm_spring_bones(
    glb_path: str | Path,
    spec: dict[str, Any] | str | Path,
    *,
    out_path: str | Path | None = None,
    repair_tangents: bool = True,
) -> dict[str, Any]:
    """Validate and inject a VRMC_springBone 1.0 extension into a GLB 2.0 file.

    Args:
        glb_path: Source GLB 2.0 file.
        spec: SpringBone spec dictionary or path to a JSON spec file.
        out_path: Destination GLB path (defaults to in-place atomic update of ``glb_path``).
        repair_tangents: Run ``repair_zero_tangents`` and verify zero invalid tangents remain.

    Returns:
        Structured summary dictionary including chain counts, structural readback, and tangent repair stats.
    """
    source = Path(glb_path)
    destination = Path(out_path) if out_path is not None else source
    if isinstance(spec, (str, Path)):
        spec_obj = json.loads(Path(spec).read_text(encoding="utf-8-sig"))
    else:
        spec_obj = spec

    chunks = _read_glb(source)
    doc = json.loads(chunks[0][1])
    nodes = doc.get("nodes", [])
    by_name = {n["name"]: i for i, n in enumerate(nodes) if "name" in n}

    colliders_out: list[dict[str, Any]] = []
    for idx, c in enumerate(spec_obj.get("colliders", [])):
        node_idx = _resolve_node_index(c["node"], by_name, len(nodes), f"colliders[{idx}]")
        shape = _validate_collider_shape(c["shape"], idx)
        colliders_out.append({"node": node_idx, "shape": shape})

    collider_groups_out: list[dict[str, Any]] = []
    for gidx, grp in enumerate(spec_obj.get("colliderGroups", [])):
        c_indices = [int(i) for i in grp.get("colliders", [])]
        for ci in c_indices:
            if not (0 <= ci < len(colliders_out)):
                raise ValueError(f"colliderGroups[{gidx}] references invalid collider index {ci}")
        entry: dict[str, Any] = {"colliders": c_indices}
        if grp.get("name"):
            entry["name"] = str(grp["name"])
        collider_groups_out.append(entry)

    springs_in = spec_obj.get("springs", [])
    if not springs_in:
        raise ValueError("SpringBone spec must contain at least one entry in 'springs'")

    springs_out: list[dict[str, Any]] = []
    for sidx, sp in enumerate(springs_in):
        sname = str(sp.get("name") or f"Spring_{sidx + 1}")
        bones = sp.get("bones") or sp.get("joints")
        if not bones or len(bones) < 2:
            raise ValueError(f"springs[{sidx}] ({sname}) must have at least 2 bone joints")

        indices: list[int] = []
        joint_overrides: list[dict[str, Any]] = []
        for jidx, item in enumerate(bones):
            if isinstance(item, dict):
                nidx = _resolve_node_index(item["node"], by_name, len(nodes), f"springs[{sidx}].joints[{jidx}]")
                indices.append(nidx)
                joint_overrides.append(item)
            else:
                nidx = _resolve_node_index(item, by_name, len(nodes), f"springs[{sidx}].bones[{jidx}]")
                indices.append(nidx)
                joint_overrides.append({})

        if "parent" in sp and sp["parent"] is not None:
            parent_idx = _resolve_node_index(sp["parent"], by_name, len(nodes), f"springs[{sidx}].parent")
            if indices[0] not in nodes[parent_idx].get("children", []):
                raise ValueError(
                    f"springs[{sidx}] ({sname}): first bone {nodes[indices[0]].get('name', indices[0])!r} "
                    f"is not a direct child of parent {nodes[parent_idx].get('name', parent_idx)!r}"
                )

        for a, b in zip(indices, indices[1:]):
            if b not in nodes[a].get("children", []):
                raise ValueError(
                    f"springs[{sidx}] ({sname}): broken hierarchy — "
                    f"{nodes[b].get('name', b)!r} is not a direct child of {nodes[a].get('name', a)!r}"
                )

        base_radius = float(sp.get("hitRadius", 0.01))
        base_stiffness = float(sp.get("stiffness", 1.0))
        stiffness_step = float(sp.get("stiffnessStep", 0.0))
        base_gravity = float(sp.get("gravityPower", 0.1))
        base_gdir = [float(v) for v in sp.get("gravityDir", [0.0, -1.0, 0.0])]
        if len(base_gdir) != 3:
            raise ValueError(f"springs[{sidx}] ({sname}): gravityDir must have 3 floats")
        base_drag = float(sp.get("dragForce", 0.5))

        joints_out: list[dict[str, Any]] = []
        for ji, (nidx, ov) in enumerate(zip(indices, joint_overrides)):
            stiff = max(0.0, float(ov.get("stiffness", base_stiffness + stiffness_step * ji)))
            joints_out.append({
                "node": nidx,
                "hitRadius": max(0.0, float(ov.get("hitRadius", base_radius))),
                "stiffness": round(stiff, 6),
                "gravityPower": max(0.0, float(ov.get("gravityPower", base_gravity))),
                "gravityDir": [float(v) for v in ov.get("gravityDir", base_gdir)],
                "dragForce": min(1.0, max(0.0, float(ov.get("dragForce", base_drag)))),
            })

        spring_entry: dict[str, Any] = {"name": sname, "joints": joints_out}
        if sp.get("center") is not None:
            spring_entry["center"] = _resolve_node_index(sp["center"], by_name, len(nodes), f"springs[{sidx}].center")
        cg_refs = [int(i) for i in sp.get("colliderGroups", [])]
        for cgi in cg_refs:
            if not (0 <= cgi < len(collider_groups_out)):
                raise ValueError(f"springs[{sidx}] ({sname}) references invalid colliderGroup index {cgi}")
        if cg_refs:
            spring_entry["colliderGroups"] = cg_refs
        springs_out.append(spring_entry)

    ext_payload: dict[str, Any] = {
        "specVersion": "1.0",
        "springs": springs_out,
    }
    if colliders_out:
        ext_payload["colliders"] = colliders_out
    if collider_groups_out:
        ext_payload["colliderGroups"] = collider_groups_out

    doc.setdefault("extensions", {})["VRMC_springBone"] = ext_payload
    used = doc.setdefault("extensionsUsed", [])
    if "VRMC_springBone" not in used:
        used.append("VRMC_springBone")

    _write_glb_json_chunk(source, destination, doc, chunks[1:])

    tangent_report: dict[str, Any] = {}
    if repair_tangents:
        tangent_report = repair_zero_tangents(destination)
        verify = repair_zero_tangents(destination)
        if verify.get("zero_tangents_repaired", 0) != 0:
            raise RuntimeError(f"Residual zero tangents after repair: {verify}")

    report = inspect_vrm_spring_bones(destination)
    report.update(tangent_report)
    return report
