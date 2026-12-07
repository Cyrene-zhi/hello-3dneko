# SPDX-License-Identifier: Apache-2.0
"""Authoritative graphics, visual rendering, and AI 3D modeling glossary service.

Parses ``docs/GRAPHICS_AND_3D_GLOSSARY.md`` (101 rendering terms + 3DNeko 3D
pipeline terms) and merges lightweight workflow metadata from
``knowledge/glossary_3dneko_meta.json`` using only the Python standard library.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from pipeline.config import REPO_ROOT

GLOSSARY_DOC_PATH = REPO_ROOT / "docs" / "GRAPHICS_AND_3D_GLOSSARY.md"
GLOSSARY_META_PATH = REPO_ROOT / "knowledge" / "glossary_3dneko_meta.json"

_HEADING_RE = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$")
_TERM_CELL_RE = re.compile(r"^\*\*(.+?)\*\*\s*(?:\((.+)\))?\s*$")
_DOMAIN_RE = re.compile(r"\[([^\[\]]+)\]")
_CAT_EN_RE = re.compile(r"^(.+?)[（(](.+?)[）)]\s*$")


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "term"


def _parse_category_header(num_str: str, raw_title: str) -> dict[str, Any]:
    m = _CAT_EN_RE.match(raw_title.strip())
    if m:
        zh, en = m.group(1).strip(), m.group(2).strip()
    else:
        zh, en = raw_title.strip(), raw_title.strip()
    return {
        "id": f"cat_{int(num_str):02d}",
        "index": int(num_str),
        "title_zh": zh,
        "title_en": en,
        "label": f"{zh} / {en}",
    }


def _parse_term_cell(cell: str) -> tuple[str, str]:
    cleaned = cell.strip()
    m = _TERM_CELL_RE.match(cleaned)
    if not m:
        plain = cleaned.replace("**", "").strip()
        return plain, ""
    en_term = m.group(1).strip()
    zh_hint = (m.group(2) or "").strip()
    return en_term, zh_hint


def _load_meta(meta_path: Path) -> dict[str, Any]:
    if not meta_path.is_file():
        return {"presets": [], "metric_links": {}, "term_meta": {}}
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            return raw
    except (OSError, json.JSONDecodeError):
        pass
    return {"presets": [], "metric_links": {}, "term_meta": {}}


def load_glossary_catalog(
    doc_path: Path = GLOSSARY_DOC_PATH,
    meta_path: Path = GLOSSARY_META_PATH,
) -> dict[str, Any]:
    """Parse the authoritative glossary markdown and merge 3DNeko metadata."""
    meta = _load_meta(meta_path)
    term_meta: dict[str, dict[str, Any]] = meta.get("term_meta") or {}

    categories: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    domains_seen: list[str] = []

    current_cat: dict[str, Any] | None = None
    seen_ids: set[str] = set()

    if doc_path.is_file():
        for raw_line in doc_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            heading = _HEADING_RE.match(line)
            if heading:
                current_cat = _parse_category_header(heading.group(1), heading.group(2))
                categories.append(current_cat)
                continue

            if current_cat is None or not line.startswith("|"):
                continue

            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) < 4:
                continue
            if cells[0].startswith("标准术语") or set(cells[0].replace(":", "").replace("-", "").strip()) == set():
                continue

            en_term, zh_desc = _parse_term_cell(cells[0])
            if not en_term:
                continue

            visual_cue = cells[1]
            mechanism = cells[2]
            domain_match = _DOMAIN_RE.search(cells[3])
            domain = domain_match.group(1).strip() if domain_match else cells[3].strip("` ")
            if domain and domain not in domains_seen:
                domains_seen.append(domain)

            base_id = _slugify(en_term)
            entry_id = base_id
            suffix = 2
            while entry_id in seen_ids:
                entry_id = f"{base_id}-{suffix}"
                suffix += 1
            seen_ids.add(entry_id)

            extra = term_meta.get(en_term) or {}
            stages = list(extra.get("stages") or [])
            if not stages:
                if domain == "3D管线":
                    stages = ["mesh_qc", "texture_polish", "export_qc"]
                elif domain == "生图":
                    stages = ["concept_2d", "texture_polish"]
                elif domain == "通用":
                    stages = ["concept_2d", "texture_polish"]
                else:
                    stages = ["texture_polish", "export_qc"]

            prompt_token = str(extra.get("prompt_token") or en_term).strip()
            qa_hint = str(extra.get("qa_hint") or "").strip()

            entries.append(
                {
                    "id": entry_id,
                    "term_en": en_term,
                    "term_zh": zh_desc,
                    "category_id": current_cat["id"],
                    "category_zh": current_cat["title_zh"],
                    "category_en": current_cat["title_en"],
                    "visual_cue": visual_cue,
                    "mechanism": mechanism,
                    "domain": domain,
                    "stages": stages,
                    "prompt_token": prompt_token,
                    "qa_hint": qa_hint,
                }
            )

    return {
        "source_doc": "docs/GRAPHICS_AND_3D_GLOSSARY.md",
        "total": len(entries),
        "categories": categories,
        "domains": domains_seen,
        "presets": list(meta.get("presets") or []),
        "metric_links": dict(meta.get("metric_links") or {}),
        "items": entries,
    }


@lru_cache(maxsize=2)
def _cached_default_catalog() -> dict[str, Any]:
    return load_glossary_catalog()


def search_glossary(
    *,
    query: str = "",
    category: str = "",
    domain: str = "",
    stage: str = "",
    limit: int = 25,
) -> dict[str, Any]:
    """Filter and rank glossary entries by EN/CN term, visual cue, mechanism, or pipeline stage."""
    catalog = _cached_default_catalog()
    q_norm = query.strip().lower()
    q_tokens = [tok for tok in re.split(r"[\s,;/，、]+", q_norm) if tok]
    cat_norm = category.strip().lower()
    dom_norm = domain.strip().lower()
    stage_norm = stage.strip().lower()
    cap = max(1, min(int(limit), 150))

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, item in enumerate(catalog["items"]):
        if cat_norm and cat_norm not in (
            item["category_id"].lower(),
            item["category_zh"].lower(),
            item["category_en"].lower(),
        ):
            continue
        if dom_norm and dom_norm != item["domain"].lower():
            continue
        if stage_norm and stage_norm not in [s.lower() for s in item["stages"]]:
            continue

        score = 0
        if q_tokens:
            en_l = item["term_en"].lower()
            zh_l = item["term_zh"].lower()
            cue_l = item["visual_cue"].lower()
            mech_l = item["mechanism"].lower()
            cat_l = f"{item['category_zh']} {item['category_en']}".lower()
            hint_l = item["qa_hint"].lower()
            haystack = " ".join((en_l, zh_l, cue_l, mech_l, cat_l, hint_l))

            if q_norm == en_l:
                score += 120
            elif q_norm in en_l or q_norm in zh_l:
                score += 80
            elif q_norm in cue_l:
                score += 65

            matched_tokens = 0
            for tok in q_tokens:
                if tok in en_l:
                    score += 35
                    matched_tokens += 1
                elif tok in zh_l:
                    score += 30
                    matched_tokens += 1
                elif tok in cue_l:
                    score += 24
                    matched_tokens += 1
                elif tok in mech_l or tok in hint_l:
                    score += 14
                    matched_tokens += 1
                elif tok in cat_l:
                    score += 10
                    matched_tokens += 1
            if matched_tokens == 0 and q_norm not in haystack:
                continue
        else:
            score = 1

        scored.append((score, idx, item))

    scored.sort(key=lambda row: (-row[0], row[1]))
    matched_items = [row[2] for row in scored]

    presets = catalog["presets"]
    if stage_norm:
        presets = [p for p in presets if p.get("stage_kind") == stage_norm] or presets

    return {
        "source_doc": catalog["source_doc"],
        "total_catalog": catalog["total"],
        "matched": len(matched_items),
        "categories": catalog["categories"],
        "domains": catalog["domains"],
        "presets": presets,
        "metric_links": catalog["metric_links"],
        "items": matched_items[:cap],
    }
