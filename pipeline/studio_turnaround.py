# SPDX-License-Identifier: Apache-2.0
"""2D turnaround & breakdown sheet helpers for Hello 3DNeko Studio.

Reuses ``pipeline.image_tools`` for slicing/preflight and ``pipeline.guards``
for zero-auto-retry paid image API safety. Strictly Apache-2.0 (zero bpy).
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import urllib.error
import urllib.request
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from pipeline.config import now_iso
from pipeline.guards import CircuitBreaker, PaidCallGuardError, redact_secrets
from pipeline.image_tools import (
    inspect_turnaround_sheet,
    make_contact_sheet,
    slice_breakdown_components,
    slice_turnaround_views,
)

MAX_UPLOAD_IMAGE_BYTES = 24 * 1024 * 1024
ALLOWED_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})

POSE_PRESETS: dict[str, dict[str, str]] = {
    "apose_40": {
        "label_zh": "40° 开放 A-Pose（二次元角色推荐）",
        "label_en": "40-deg Open A-Pose (Anime Character)",
        "instruction": (
            "Symmetrical 40-degree open A-pose with arms cleanly separated from torso and skirt, "
            "legs slightly apart, neutral standing silhouette for clean 3D rigging."
        ),
    },
    "tpose": {
        "label_zh": "标准 T-Pose（通用人形）",
        "label_en": "Standard T-Pose (Humanoid)",
        "instruction": "Symmetrical horizontal T-pose, palms down, straight legs, clear silhouette.",
    },
    "prop_ortho": {
        "label_zh": "道具 / 硬表面正交三视图",
        "label_en": "Prop / Hard-Surface Orthogonal 3-View",
        "instruction": (
            "True orthographic front, side, and back elevation views of a single standalone 3D prop, "
            "crisp beveled edges, aligned top and base lines, zero perspective foreshortening."
        ),
    },
}


def build_turnaround_prompt(
    *,
    brief: str,
    pose_preset: str = "apose_40",
    style_notes: str = "",
    glossary_terms: list[str] | None = None,
    part_names: list[str] | None = None,
) -> dict[str, Any]:
    """Compose a production-ready Stage 1 turnaround prompt."""
    cleaned_brief = str(brief or "").strip()
    if not cleaned_brief:
        raise ValueError("Design brief is required to build a turnaround prompt")

    preset_key = pose_preset if pose_preset in POSE_PRESETS else "apose_40"
    preset = POSE_PRESETS[preset_key]
    terms = [str(t).strip() for t in (glossary_terms or []) if str(t).strip()]
    parts = [str(p).strip() for p in (part_names or []) if str(p).strip()]

    lines = [
        "Create a clean horizontal 3-view orthogonal turnaround sheet (Front, Side, Back arranged left-to-right).",
        f"Subject Brief: {cleaned_brief}",
        f"Pose & Framing: {preset['instruction']}",
        "Layout Rules: Solid flat #FFFFFF pure white background, aligned head/top and feet/base heights across all 3 views, "
        "even neutral studio lighting, ZERO text, ZERO labels, ZERO grid lines, ZERO borders or cast ground shadows.",
    ]
    if style_notes.strip():
        lines.append(f"Visual Style: {style_notes.strip()}")
    if terms:
        lines.append(f"Graphics & Material Cues: {', '.join(terms)}")
    if parts:
        lines.append(f"Key Modular Parts to Keep Clearly Separated: {', '.join(parts)}")

    return {
        "pose_preset": preset_key,
        "pose_label_zh": preset["label_zh"],
        "pose_label_en": preset["label_en"],
        "prompt": "\n".join(lines),
        "terms": terms,
        "parts": parts,
    }


def _decode_data_url_png(data_url: str) -> bytes:
    raw = str(data_url or "").strip()
    if "," in raw and raw.lower().startswith("data:"):
        _, b64_part = raw.split(",", 1)
    else:
        b64_part = raw
    decoded = base64.b64decode(b64_part, validate=True)
    if len(decoded) > MAX_UPLOAD_IMAGE_BYTES:
        raise ValueError(f"Uploaded image exceeds {MAX_UPLOAD_IMAGE_BYTES // (1024 * 1024)} MB limit")
    with Image.open(BytesIO(decoded)) as im:
        im.verify()
    return decoded


def ingest_turnaround_sheet(
    workspace_dir: Path,
    *,
    src_path: Path | None = None,
    image_data_url: str = "",
    breakdown_path: Path | None = None,
    part_names: list[str] | None = None,
    brief: str = "",
    pose_preset: str = "apose_40",
    prompt_used: str = "",
    source_kind: str = "upload",
) -> dict[str, Any]:
    """Save, preflight-inspect, and auto-slice a turnaround sheet into 1024px white-BG views."""
    run_id = f"trn_{time_tag()}_{uuid.uuid4().hex[:6]}"
    run_dir = (workspace_dir / "turnarounds" / run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    source_png = run_dir / "source_turnaround.png"

    if src_path is not None:
        resolved = Path(src_path).resolve(strict=True)
        if not resolved.is_file():
            raise ValueError(f"Turnaround image not found: {src_path}")
        if resolved.suffix.lower() not in ALLOWED_IMAGE_SUFFIXES:
            raise ValueError(f"Unsupported image suffix '{resolved.suffix}'")
        with Image.open(resolved) as im:
            im.convert("RGB").save(source_png, "PNG")
    elif image_data_url.strip():
        img_bytes = _decode_data_url_png(image_data_url)
        with Image.open(BytesIO(img_bytes)) as im:
            im.convert("RGB").save(source_png, "PNG")
    else:
        raise ValueError("Provide either 'image_path' or 'image_data_url'")

    preflight = inspect_turnaround_sheet(source_png)

    views_dir = run_dir / "views"
    slice_paths: list[Path] = []
    slice_error = ""
    try:
        slice_paths = slice_turnaround_views(source_png, views_dir)
    except Exception as exc:
        slice_error = str(exc)

    # Flatten sliced PNGs into run_dir with safe names for clean URL serving while keeping views/ copies.
    view_records: list[dict[str, Any]] = []
    role_labels = ["front", "side", "back"]
    for idx, sp in enumerate(slice_paths):
        role = role_labels[idx] if idx < len(role_labels) else f"view_{idx + 1}"
        flat_name = f"slice_{idx + 1:02d}_{role}.png"
        flat_dst = run_dir / flat_name
        shutil.copy2(sp, flat_dst)
        view_records.append(
            {
                "role": role,
                "name": sp.name,
                "path": str(sp),
                "url": f"/api/workspace/media/turnarounds/{run_id}/{flat_name}",
            }
        )

    breakdown_records: list[dict[str, Any]] = []
    if breakdown_path is not None:
        b_resolved = Path(breakdown_path).resolve(strict=True)
        if b_resolved.is_file() and b_resolved.suffix.lower() in ALLOWED_IMAGE_SUFFIXES:
            b_src = run_dir / "source_breakdown.png"
            with Image.open(b_resolved) as bim:
                bim.convert("RGB").save(b_src, "PNG")
            raw_parts = slice_breakdown_components(
                b_src,
                run_dir / "parts",
                prefix="part",
                labels_hint=part_names or None,
            )
            for idx, item in enumerate(raw_parts):
                flat_name = f"part_{idx + 1:02d}.png"
                shutil.copy2(Path(item["path"]), run_dir / flat_name)
                breakdown_records.append(
                    {
                        "name": item["name"],
                        "path": item["path"],
                        "url": f"/api/workspace/media/turnarounds/{run_id}/{flat_name}",
                        "area_px": item["area_px"],
                    }
                )

    overview_url = ""
    overview_path = ""
    if slice_paths:
        ov_file = run_dir / "00_overview.png"
        make_contact_sheet(slice_paths, ov_file, cols=min(3, len(slice_paths)))
        overview_path = str(ov_file)
        overview_url = f"/api/workspace/media/turnarounds/{run_id}/00_overview.png"

    bundle = {
        "run_id": run_id,
        "created_at": now_iso(),
        "source_kind": source_kind,
        "brief": brief,
        "pose_preset": pose_preset,
        "prompt": prompt_used,
        "source_path": str(source_png),
        "source_url": f"/api/workspace/media/turnarounds/{run_id}/source_turnaround.png",
        "overview_path": overview_path,
        "overview_url": overview_url,
        "views": view_records,
        "breakdown_parts": breakdown_records,
        "preflight": preflight,
        "slice_error": slice_error,
        "ready_for_3d": bool(preflight.get("passed") and len(view_records) == 3),
    }
    (run_dir / "turnaround_bundle.json").write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return bundle


def time_tag() -> str:
    return now_iso().replace(":", "").replace("-", "").replace("+", "_").split("_")[0]


def generate_turnaround_openai_compat(
    *,
    workspace_dir: Path,
    prompt: str,
    breaker: CircuitBreaker,
    base_url: str = "",
    model: str = "gpt-image-1",
    size: str = "1536x1024",
    api_key_env: str = "HELLO_3DNEKO_IMAGE_API_KEY",
    dry_run: bool = True,
) -> dict[str, Any]:
    """Single-shot, zero-auto-retry OpenAI-compatible /v1/images/generations call."""
    endpoint_root = (
        base_url.strip()
        or os.environ.get("HELLO_3DNEKO_IMAGE_API_BASE", "").strip()
        or "https://api.openai.com/v1"
    ).rstrip("/")
    endpoint = f"{endpoint_root}/images/generations"
    key_env = api_key_env.strip() or "HELLO_3DNEKO_IMAGE_API_KEY"
    plan = {
        "status": "dry_run",
        "channel": "openai_compat",
        "endpoint": endpoint,
        "model": model,
        "size": size,
        "api_key_env": key_env,
        "key_configured": bool(os.environ.get(key_env, "").strip() or os.environ.get("OPENAI_API_KEY", "").strip()),
        "prompt": prompt,
    }
    if dry_run:
        return plan

    api_key = os.environ.get(key_env, "").strip() or os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise PaidCallGuardError(
            f"Missing image API key in environment variable '{key_env}' (or OPENAI_API_KEY)."
        )

    breaker.check_before_call("turnaround_image_generate")
    body = json.dumps({"model": model, "prompt": prompt, "size": size, "n": 1}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    succeeded = False
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        item = (payload.get("data") or [{}])[0]
        if item.get("b64_json"):
            img_bytes = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            with urllib.request.urlopen(str(item["url"]), timeout=60) as dl:
                img_bytes = dl.read(MAX_UPLOAD_IMAGE_BYTES + 1)
                if len(img_bytes) > MAX_UPLOAD_IMAGE_BYTES:
                    raise PaidCallGuardError("Downloaded turnaround image exceeds size limit")
        else:
            raise PaidCallGuardError("Image API response contained neither b64_json nor url")
        succeeded = True
    except PaidCallGuardError:
        raise
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        raise PaidCallGuardError(redact_secrets(f"Turnaround image API call failed (zero auto-retry): {exc}")) from None
    finally:
        breaker.record_attempt(succeeded)

    data_url = "data:image/png;base64," + base64.b64encode(img_bytes).decode("ascii")
    return ingest_turnaround_sheet(
        workspace_dir,
        image_data_url=data_url,
        prompt_used=prompt,
        source_kind="openai_compat_api",
    )
