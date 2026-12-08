# SPDX-License-Identifier: Apache-2.0
"""MCP JSON-RPC 2.0 protocol router, tool schema registry, and retopo progress inspector.

Zero third-party dependencies and zero circular imports against ``studio_server``.
All Studio state mutations and subprocess tasks are delegated to the supplied
``manager`` object matching the ``StudioStateManager`` contract.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Callable

from pipeline.studio_glossary import search_glossary

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO: dict[str, str] = {
    "name": "hello-3dneko-studio",
    "version": "1.1.0",
}

TICKET_STATUSES: tuple[str, ...] = ("open", "in_progress", "resolved", "wont_fix")
TICKET_LIST_STATUSES: tuple[str, ...] = ("all", *TICKET_STATUSES)
PYMESHLAB_OPERATIONS: tuple[str, ...] = ("qecd-with-texture", "close-holes", "alpha-wrap")
DEFAULT_RETOPO_MIN_FACES: int = 2500
DEFAULT_RETOPO_MAX_FACES: int = 22000

_ITER_DIR_RE = re.compile(r"^iter_(\d+)(?:_(.+))?$")


class MCPInvalidParamsError(ValueError):
    """Raised when MCP request/tool arguments fail schema or semantic validation."""


class MCPToolNotFoundError(KeyError):
    """Raised when an MCP tools/call request references an unregistered tool name."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""


def _exc_message(exc: BaseException) -> str:
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])
    return str(exc)


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    """Safely read a JSON object file, silently returning None on partial/corrupt writes."""
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def _max_score(current: float | None, candidate: float | None) -> float | None:
    if candidate is None:
        return current
    return candidate if current is None or candidate > current else current


def _build_progress(
    phase: str,
    *,
    max_iters: int,
    current_iter: int = 0,
    completed_iters: int = 0,
    latest_strategy: str = "",
    best_score: float | None = None,
    attempts: list[dict[str, Any]] | None = None,
    baseline_summary: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "phase": phase,
        "current_iter": current_iter,
        "completed_iters": completed_iters,
        "max_iters": max_iters,
        "latest_strategy": latest_strategy,
        "best_score": best_score,
        "attempts": attempts if attempts is not None else [],
    }
    out.update(extra)
    if baseline_summary is not None:
        out["baseline_summary"] = baseline_summary
    return out


def _scan_attempt_dir(iter_dir: Path, fallback_iter: int) -> dict[str, Any]:
    match = _ITER_DIR_RE.match(iter_dir.name)
    dir_iter = int(match.group(1)) if match else fallback_iter
    dir_strategy = (match.group(2) or "") if match else ""

    plan = _read_json_dict(iter_dir / "repair_plan.json")
    plan_iter = _as_int(plan.get("iteration")) if plan is not None else None
    iteration = plan_iter if plan_iter is not None else dir_iter
    plan_strategy = plan.get("strategy_id") if plan is not None else None
    strategy_id = (
        plan_strategy.strip()
        if isinstance(plan_strategy, str) and plan_strategy.strip()
        else dir_strategy
    )

    try:
        toolkit_exec_exists = (iter_dir / "toolkit_exec.json").is_file()
    except OSError:
        toolkit_exec_exists = False

    verdict = _read_json_dict(iter_dir / "validation_verdict.json")
    if verdict is not None:
        score = _as_float(verdict.get("score"))
        passed: bool | None = bool(verdict.get("passed"))
        raw_blockers = verdict.get("blocking_failures")
        blocking_failures = list(raw_blockers) if isinstance(raw_blockers, list) else []
        status = "passed" if passed else "rejected"
    else:
        score = None
        passed = None
        blocking_failures = []
        status = "validating" if toolkit_exec_exists else "running_toolkit"

    return {
        "dir": iter_dir.name,
        "iteration": iteration,
        "strategy_id": strategy_id,
        "toolkit_exec_exists": toolkit_exec_exists,
        "validated": verdict is not None,
        "status": status,
        "passed": passed,
        "score": score,
        "blocking_failures": blocking_failures,
    }


def inspect_retopo_progress(work_dir: Path, max_iters: int = 5) -> dict[str, Any]:
    """Scan a closed-loop retopo working directory and summarize real-time progress.

    Pure read-only filesystem inspection that tolerates missing directories and
    partially written JSON files during concurrent subprocess execution.
    """
    root = Path(work_dir)
    max_iters_int = max(1, int(max_iters))
    if not root.is_dir():
        return _build_progress("queued", max_iters=max_iters_int)

    baseline = _read_json_dict(root / "01_baseline_detector.json")
    baseline_summary = (
        {
            "mesh_count": baseline.get("mesh_count"),
            "total_faces_raw": baseline.get("total_faces_raw"),
            "asset_tags": (
                list(baseline["asset_tags"]) if isinstance(baseline.get("asset_tags"), list) else []
            ),
        }
        if baseline is not None
        else None
    )

    attempts: list[dict[str, Any]] = []
    attempts_dir = root / "attempts"
    if attempts_dir.is_dir():
        try:
            iter_dirs = sorted(
                (p for p in attempts_dir.iterdir() if p.is_dir() and p.name.startswith("iter_")),
                key=lambda p: p.name,
            )
        except OSError:
            iter_dirs = []
        attempts = [_scan_attempt_dir(p, idx) for idx, p in enumerate(iter_dirs, start=1)]

    completed_iters = sum(1 for item in attempts if item["validated"])
    current_iter = max((item["iteration"] for item in attempts), default=0)
    latest_strategy = next(
        (item["strategy_id"] for item in reversed(attempts) if item["strategy_id"]),
        "",
    )
    best_score: float | None = None
    for item in attempts:
        best_score = _max_score(best_score, item["score"])

    scorecard = _read_json_dict(root / "delivery_scorecard.json")
    if scorecard is not None:
        final_verdict = scorecard.get("final_verdict")
        final_score = _as_float(final_verdict.get("score")) if isinstance(final_verdict, dict) else None
        best_score = _max_score(best_score, final_score)
        iters_used = _as_int(scorecard.get("iterations_used"))
        if iters_used is not None:
            current_iter = max(current_iter, iters_used)
            completed_iters = max(completed_iters, iters_used)
        else:
            iters_used = completed_iters
        sc_max = _as_int(scorecard.get("max_iterations"))
        sc_strat = scorecard.get("strategy_id")
        strategy_id = (
            sc_strat.strip() if isinstance(sc_strat, str) and sc_strat.strip() else latest_strategy
        )
        deliverables = scorecard.get("deliverables")
        history = scorecard.get("attempt_history")
        return _build_progress(
            "delivered",
            max_iters=sc_max if sc_max is not None and sc_max > 0 else max_iters_int,
            current_iter=current_iter,
            completed_iters=completed_iters,
            latest_strategy=strategy_id,
            best_score=best_score,
            attempts=attempts,
            baseline_summary=baseline_summary,
            strategy_id=strategy_id,
            iterations_used=iters_used,
            final_score=final_score if final_score is not None else best_score,
            deliverables=dict(deliverables) if isinstance(deliverables, dict) else {},
            attempt_history=list(history) if isinstance(history, list) else [],
        )

    failure = _read_json_dict(root / "failure_report.json")
    if failure is not None:
        raw_status = failure.get("status")
        phase = raw_status.strip() if isinstance(raw_status, str) and raw_status.strip() else "failed"
        iters_used = _as_int(failure.get("iterations_used"))
        current_iter = max(current_iter, iters_used) if iters_used is not None else current_iter
        fail_max = _as_int(failure.get("max_iterations"))
        history_strategy = ""
        raw_history = failure.get("attempt_history")
        if isinstance(raw_history, list):
            for entry in raw_history:
                if isinstance(entry, dict):
                    best_score = _max_score(best_score, _as_float(entry.get("score")))
                    if isinstance(entry.get("strategy_id"), str) and entry["strategy_id"].strip():
                        history_strategy = entry["strategy_id"].strip()
        return _build_progress(
            phase,
            max_iters=fail_max if fail_max is not None and fail_max > 0 else max_iters_int,
            current_iter=current_iter,
            completed_iters=completed_iters,
            latest_strategy=latest_strategy or history_strategy,
            best_score=best_score,
            attempts=attempts,
            baseline_summary=baseline_summary,
            outcome_kind=str(failure.get("outcome_kind") or ""),
            reason=str(failure.get("reason") or ""),
            iterations_used=iters_used if iters_used is not None else completed_iters,
        )

    if attempts:
        return _build_progress(
            "running_iteration",
            max_iters=max_iters_int,
            current_iter=current_iter,
            completed_iters=completed_iters,
            latest_strategy=latest_strategy,
            best_score=best_score,
            attempts=attempts,
            baseline_summary=baseline_summary,
        )
    if baseline_summary is not None:
        return _build_progress(
            "baseline_ready", max_iters=max_iters_int, baseline_summary=baseline_summary
        )
    return _build_progress("initializing", max_iters=max_iters_int)


# ---------------------------------------------------------------------------
# Strict JSON Type & MCP-Edge Validators
# ---------------------------------------------------------------------------


def _require_str(args: dict[str, Any], key: str, *, allow_empty: bool = False) -> str:
    if key not in args or args[key] is None:
        raise MCPInvalidParamsError(f"Missing required string parameter '{key}'")
    raw = args[key]
    if not isinstance(raw, str):
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a string")
    val = raw.strip()
    if not allow_empty and not val:
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a non-empty string")
    return val


def _opt_str(
    args: dict[str, Any],
    key: str,
    default: str | None = None,
    *,
    allow_empty: bool = True,
) -> str | None:
    if key not in args or args[key] is None:
        return default
    raw = args[key]
    if not isinstance(raw, str):
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a string")
    val = raw.strip()
    if not allow_empty and not val:
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a non-empty string")
    return val


def _opt_int(
    args: dict[str, Any],
    key: str,
    default: int | None = None,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    if key not in args or args[key] is None:
        return default
    raw = args[key]
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise MCPInvalidParamsError(f"Parameter '{key}' must be an integer")
    if minimum is not None and raw < minimum:
        raise MCPInvalidParamsError(f"Parameter '{key}' must be >= {minimum} (got {raw})")
    if maximum is not None and raw > maximum:
        raise MCPInvalidParamsError(f"Parameter '{key}' must be <= {maximum} (got {raw})")
    return raw


def _opt_float(args: dict[str, Any], key: str, default: float | None = None) -> float | None:
    if key not in args or args[key] is None:
        return default
    raw = args[key]
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a number")
    val = float(raw)
    if not math.isfinite(val):
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a finite number")
    return val


def _opt_bool(args: dict[str, Any], key: str, default: bool | None = None) -> bool | None:
    if key not in args or args[key] is None:
        return default
    raw = args[key]
    if not isinstance(raw, bool):
        raise MCPInvalidParamsError(f"Parameter '{key}' must be a boolean")
    return raw


# ---------------------------------------------------------------------------
# Declarative MCP Tool Specifications (Draft-07 JSON Schema, 13 Tools)
# ---------------------------------------------------------------------------

MCP_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "studio_get_state",
        "description": (
            "Read current Hello 3DNeko Studio stage, active agent, headless Blender "
            "status, visual metrics, and active jobs snapshot."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_list_tickets",
        "description": (
            "List visual pin tickets for a Studio stage (with optional lifecycle "
            "status filter) together with pending MCP dispatch queue items."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage, e.g. s1, s2, s3).",
                },
                "status": {
                    "type": "string",
                    "enum": list(TICKET_LIST_STATUSES),
                    "default": "all",
                    "description": "Filter tickets by status ('all' returns every ticket).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_add_log",
        "description": "Push a live progress message into the Studio UI stream panel.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required non-empty log message.",
                },
                "tag": {
                    "type": "string",
                    "default": "MCP-AGENT",
                    "description": "Short tag label shown beside the log entry (default 'MCP-AGENT').",
                },
            },
            "required": ["message"],
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_trigger_blender_preview",
        "description": (
            "Run headless Blender to inspect mesh telemetry and render front/3-4/back "
            "preview images into the Studio stage."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage).",
                },
                "input_path": {
                    "type": "string",
                    "description": (
                        "Optional path to a .glb, .gltf, or .blend asset file. "
                        "If omitted or empty, defaults to the target stage's bound asset_path "
                        "(or renders the built-in procedural demo mesh when no stage asset is bound)."
                    ),
                },
                "res": {
                    "type": "integer",
                    "minimum": 256,
                    "maximum": 1024,
                    "default": 512,
                    "description": "Render resolution in pixels (256..1024).",
                },
                "samples": {
                    "type": "integer",
                    "minimum": 4,
                    "maximum": 64,
                    "default": 12,
                    "description": "Cycles render samples (4..64).",
                },
                "sync": {
                    "type": "boolean",
                    "default": True,
                    "description": "Wait for preview completion (true) or launch asynchronously (false).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_submit_candidate",
        "description": (
            "Register a newly produced candidate model snapshot/path and wake the "
            "Studio human-in-the-loop approval gate."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "candidate_name": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required display name for the candidate snapshot.",
                },
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage).",
                },
                "summary": {
                    "type": "string",
                    "description": "Optional change summary for human review.",
                },
                "asset_path": {
                    "type": "string",
                    "description": "Optional validated .glb/.gltf/.blend path for this candidate.",
                },
            },
            "required": ["candidate_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_run_triage",
        "description": (
            "Run headless per-part geometry triage on a 3D asset to classify tags and "
            "recommended retopology routes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {
                    "type": "string",
                    "description": "Optional .glb/.gltf/.blend asset path (defaults to stage asset_path).",
                },
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage).",
                },
                "sync": {
                    "type": "boolean",
                    "default": False,
                    "description": "If false (default), run in background and return job; if true, wait and return job + profile.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_start_retopo",
        "description": (
            "Launch an asynchronous closed-loop retopology & 6-pillar validation "
            "subprocess job, trackable via studio_get_job_status and cancellable via studio_cancel_job."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {
                    "type": "string",
                    "description": "Optional .glb/.gltf/.blend asset path (defaults to stage asset_path).",
                },
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage).",
                },
                "max_iters": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 12,
                    "default": 5,
                    "description": "Maximum closed-loop repair iterations (1..12).",
                },
                "min_faces": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Optional minimum face count acceptance threshold.",
                },
                "max_faces": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Optional maximum face count acceptance threshold.",
                },
                "min_quad_ratio": {
                    "type": "number",
                    "exclusiveMinimum": 0.0,
                    "maximum": 1.0,
                    "description": "Optional minimum quad ratio in (0.0, 1.0].",
                },
                "min_valence4_ratio": {
                    "type": "number",
                    "exclusiveMinimum": 0.0,
                    "maximum": 1.0,
                    "description": "Optional minimum valence-4 vertex ratio in (0.0, 1.0].",
                },
                "pymeshlab_operation": {
                    "type": "string",
                    "enum": list(PYMESHLAB_OPERATIONS),
                    "description": "Optional isolated PyMeshLab operation route.",
                },
                "dry_run": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true, validate parameters and run retopo CLI in --dry-run mode.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_get_job_status",
        "description": (
            "Inspect a specific background job (with live filesystem retopo progress "
            "refresh) or list recent Studio jobs filtered by kind/status."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {
                    "type": "string",
                    "description": "Optional specific job id to fetch detailed status and progress.",
                },
                "kind": {
                    "type": "string",
                    "description": "Optional job kind filter when listing jobs (e.g. retopo, triage, blender_preview).",
                },
                "status": {
                    "type": "string",
                    "description": "Optional job status filter when listing jobs (e.g. running, completed, failed, cancelled).",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                    "description": "Maximum number of jobs returned when job_id is omitted (1..50).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_cancel_job",
        "description": "Terminate a running Studio subprocess job (retopo, preview, or CLI agent).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required job id to cancel.",
                },
            },
            "required": ["job_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_switch_asset",
        "description": (
            "Switch the active Studio stage, bind a validated .glb/.gltf/.blend asset "
            "path, and/or activate a recorded candidate snapshot."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage_id": {
                    "type": "string",
                    "description": "Optional target stage id (defaults to active stage).",
                },
                "asset_path": {
                    "type": "string",
                    "description": "Optional validated .glb/.gltf/.blend path to bind to the stage.",
                },
                "snapshot_id": {
                    "type": "string",
                    "description": "Optional snapshot id within the stage to activate.",
                },
                "activate": {
                    "type": "boolean",
                    "default": True,
                    "description": "Whether to switch active_stage to stage_id (default true).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_create_ticket",
        "description": "Create a new visual pin defect ticket on a Studio stage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "note": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required non-empty issue description.",
                },
                "part": {
                    "type": "string",
                    "default": "Primary_Mesh",
                    "description": "Target mesh part name (default 'Primary_Mesh').",
                },
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage).",
                },
                "pose": {
                    "type": "string",
                    "description": "Optional camera/viewport pose label.",
                },
                "yaw": {
                    "type": "integer",
                    "description": "Optional viewport orbit yaw angle in degrees.",
                },
                "pitch": {
                    "type": "integer",
                    "description": "Optional viewport orbit pitch angle in degrees.",
                },
                "x": {
                    "type": "integer",
                    "minimum": 2,
                    "maximum": 98,
                    "description": "Optional pin X coordinate percentage (2..98).",
                },
                "y": {
                    "type": "integer",
                    "minimum": 2,
                    "maximum": 98,
                    "description": "Optional pin Y coordinate percentage (2..98).",
                },
                "author": {
                    "type": "string",
                    "default": "mcp_agent",
                    "description": "Ticket author identifier (default 'mcp_agent').",
                },
            },
            "required": ["note"],
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_update_ticket",
        "description": (
            "Update an existing visual ticket's lifecycle status, resolution receipt, "
            "checked state, or note text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required ticket id to update.",
                },
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id; when omitted, resolves ticket_id across stages.",
                },
                "status": {
                    "type": "string",
                    "enum": list(TICKET_STATUSES),
                    "description": "New ticket lifecycle status.",
                },
                "resolution": {
                    "type": "string",
                    "description": "Resolution receipt note explaining how the issue was addressed.",
                },
                "checked": {
                    "type": "boolean",
                    "description": "Explicit checked state; omitted values auto-sync on status transitions.",
                },
                "note": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Updated ticket note text.",
                },
            },
            "required": ["ticket_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_pull_dispatch",
        "description": (
            "Peek or claim/dequeue pending task packs from the Studio MCP dispatch queue."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id filter.",
                },
                "job_id": {
                    "type": "string",
                    "description": "Optional dispatch job id filter.",
                },
                "ack": {
                    "type": "boolean",
                    "default": False,
                    "description": "If false (default), inspect without removing; if true, dequeue and mark job claimed.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_search_glossary",
        "description": (
            "Search the built-in 125-term graphics, visual rendering, and AI 3D "
            "modeling glossary by English/Chinese term, visual cue, category, domain, or stage."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional search text matching EN/CN term, visual cue, or mechanism.",
                },
                "category": {
                    "type": "string",
                    "description": "Optional category id (e.g. 'cat_03') or Chinese/English category name.",
                },
                "domain": {
                    "type": "string",
                    "enum": ["通用", "引擎", "生图", "3D管线"],
                    "description": "Optional applicability domain filter.",
                },
                "stage": {
                    "type": "string",
                    "enum": ["concept_2d", "model_3d", "mesh_qc", "texture_polish", "export_qc"],
                    "description": "Optional Studio lifecycle stage filter.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 150,
                    "default": 15,
                    "description": "Maximum number of matched terms to return (1..150).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_list_mcp_activity",
        "description": (
            "Inspect recent MCP tool calls, linked job IDs, durations, and whether "
            "the Studio operator has enabled MCP Dispatch Hold."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_name": {
                    "type": "string",
                    "description": "Optional tool name filter.",
                },
                "status": {
                    "type": "string",
                    "enum": ["ok", "error", "blocked"],
                    "description": "Optional activity status filter.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 20,
                    "description": "Maximum number of recent MCP activity entries to return (1..100).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_register_turnaround",
        "description": (
            "Register a generated 2D orthogonal turnaround sheet (and optional modular "
            "breakdown sheet), auto-slice 1024px white-BG views, run alignment preflight, "
            "and wake the Studio human approval gate."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "image_path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Local path to the horizontal 3-view turnaround PNG/JPG/WebP.",
                },
                "stage_id": {
                    "type": "string",
                    "description": "Optional target stage id (defaults to active stage).",
                },
                "breakdown_path": {
                    "type": "string",
                    "description": "Optional modular garment/prop breakdown sheet path.",
                },
                "brief": {
                    "type": "string",
                    "description": "Optional design brief summary.",
                },
                "pose_preset": {
                    "type": "string",
                    "enum": ["apose_40", "tpose", "prop_ortho"],
                    "default": "apose_40",
                    "description": "Pose preset used for this turnaround.",
                },
            },
            "required": ["image_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_start_3d_generation",
        "description": (
            "Dry-run or launch an idempotent BYOK AI 3D modeling job "
            "(Tencent Hunyuan3D, Tripo3D v3, Meshy v2, Hyper3D Rodin CLI, or open HTTP 3D API), "
            "persisting external_id before polling and streaming progress to Studio Monitor."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage_id": {
                    "type": "string",
                    "description": "Optional stage id (defaults to active stage).",
                },
                "provider": {
                    "type": "string",
                    "enum": ["hunyuan3d", "tripo3d", "meshy", "rodin_cli", "generic_http"],
                    "default": "hunyuan3d",
                    "description": "AI 3D modeling provider adapter.",
                },
                "action": {
                    "type": "string",
                    "enum": ["generate", "rapid", "bang", "rigging"],
                    "default": "generate",
                    "description": "Modeling action to execute ('generate', 'rapid' for Hunyuan3D Rapid, or 'bang'/'rigging' for Rodin).",
                },
                "images": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of local PNG/JPG image paths (auto-uses stage turnaround views when omitted).",
                },
                "prompt": {
                    "type": "string",
                    "description": "Optional text guidance prompt.",
                },
                "tier": {
                    "type": "string",
                    "default": "Gen-2.5-High",
                    "description": "Quality tier (for Rodin CLI).",
                },
                "mesh_mode": {
                    "type": "string",
                    "default": "Raw",
                    "description": "Mesh mode (Raw or Quad).",
                },
                "source_external_id": {
                    "type": "string",
                    "description": "Parent external_id when running 'bang' or 'rigging'.",
                },
                "dry_run": {
                    "type": "boolean",
                    "default": True,
                    "description": "Default true for zero-cost preflight; set false to execute paid API.",
                },
                "sync": {
                    "type": "boolean",
                    "default": False,
                    "description": "Wait until download finishes (true) or track asynchronously in Studio Monitor (false).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_list_skill_nodes",
        "description": (
            "List all built-in Hello 3DNeko Skill-driven repair capability nodes "
            "(triage, retopo, visual surgical cull, UV bake/overlap repair, HD UV retexture "
            "reprojection, hair rebuild, cloth rig/audit, hard-surface GRE, SpringBone/GLB QA) "
            "together with their bound SKILL.md runbooks and CLI templates."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "studio_read_skill_node",
        "description": (
            "Read the authoritative SKILL.md and reference SOP Markdown documents for a specific "
            "Studio repair capability node so the Agent can follow the exact SOP before repairing a 3D model."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["skill_id"],
            "properties": {
                "skill_id": {
                    "type": "string",
                    "description": "Skill capability node ID (from studio_list_skill_nodes, e.g. 'skill_uv_hd_retex').",
                },
                "max_chars": {
                    "type": "integer",
                    "minimum": 1000,
                    "maximum": 64000,
                    "default": 18000,
                    "description": "Maximum total Markdown characters to return.",
                },
            },
            "additionalProperties": False,
        },
    },
]

_TOOL_ALLOWED_KEYS: dict[str, frozenset[str]] = {
    spec["name"]: frozenset(spec["inputSchema"]["properties"])
    for spec in MCP_TOOL_SPECS
}


# ---------------------------------------------------------------------------
# Tool Handlers (13 Tools)
# ---------------------------------------------------------------------------


def _tool_get_state(manager: Any, args: dict[str, Any]) -> Any:
    del args
    return manager.snapshot_state()


def _tool_list_tickets(manager: Any, args: dict[str, Any]) -> dict[str, Any]:
    stage_id = _opt_str(args, "stage_id") or None
    status = _opt_str(args, "status", default="all", allow_empty=False)
    assert status is not None
    return manager.list_tickets(stage_id=stage_id, status=status)


def _tool_add_log(manager: Any, args: dict[str, Any]) -> Any:
    message = _require_str(args, "message")
    tag = _opt_str(args, "tag", default="MCP-AGENT") or "MCP-AGENT"
    return manager.add_log(tag, message)


def _tool_trigger_blender_preview(manager: Any, args: dict[str, Any]) -> Any:
    sid = manager.resolve_stage_id(_opt_str(args, "stage_id") or None)
    input_path = _opt_str(args, "input_path", default="") or ""
    res = _opt_int(args, "res", default=512, minimum=256, maximum=1024)
    samples = _opt_int(args, "samples", default=12, minimum=4, maximum=64)
    sync = _opt_bool(args, "sync", default=True)
    assert res is not None and samples is not None and sync is not None
    return manager.start_blender_preview(
        stage_id=sid,
        input_path=input_path,
        res=res,
        samples=samples,
        sync=sync,
        fallback_stage_asset=True,
    )


def _tool_submit_candidate(manager: Any, args: dict[str, Any]) -> Any:
    candidate_name = _require_str(args, "candidate_name")
    stage_id = _opt_str(args, "stage_id") or None
    summary = _opt_str(args, "summary", default="") or ""
    asset_path = _opt_str(args, "asset_path") or None
    return manager.submit_candidate(
        stage_id=stage_id,
        candidate_name=candidate_name,
        summary=summary,
        asset_path=asset_path,
    )


def _tool_run_triage(manager: Any, args: dict[str, Any]) -> dict[str, Any]:
    stage_id = _opt_str(args, "stage_id") or None
    input_path = _opt_str(args, "input_path", default="") or ""
    sync = _opt_bool(args, "sync", default=False)
    assert sync is not None
    res = manager.start_triage(stage_id=stage_id, input_path=input_path, sync=sync)
    if isinstance(res, dict) and "job" in res:
        return res
    return {"job": res}


def _tool_start_retopo(manager: Any, args: dict[str, Any]) -> Any:
    stage_id = _opt_str(args, "stage_id") or None
    input_path = _opt_str(args, "input_path", default="") or ""
    max_iters = _opt_int(args, "max_iters", default=5)
    min_faces = _opt_int(args, "min_faces")
    max_faces = _opt_int(args, "max_faces")
    min_quad_ratio = _opt_float(args, "min_quad_ratio")
    min_valence4_ratio = _opt_float(args, "min_valence4_ratio")
    pymeshlab_operation = _opt_str(args, "pymeshlab_operation", allow_empty=False)
    dry_run = _opt_bool(args, "dry_run", default=False)
    assert max_iters is not None and dry_run is not None
    return manager.start_retopo(
        stage_id=stage_id,
        input_path=input_path,
        max_iters=max_iters,
        min_faces=min_faces,
        max_faces=max_faces,
        min_quad_ratio=min_quad_ratio,
        min_valence4_ratio=min_valence4_ratio,
        pymeshlab_operation=pymeshlab_operation,
        dry_run=dry_run,
    )


def _tool_get_job_status(manager: Any, args: dict[str, Any]) -> Any:
    job_id = _opt_str(args, "job_id") or None
    kind = _opt_str(args, "kind") or None
    status = _opt_str(args, "status") or None
    limit = _opt_int(args, "limit", default=10)
    assert limit is not None
    return manager.get_job_status(
        job_id=job_id,
        kind=kind,
        status=status,
        limit=limit,
    )


def _tool_cancel_job(manager: Any, args: dict[str, Any]) -> dict[str, Any]:
    job_id = _require_str(args, "job_id")
    if not manager.has_job(job_id):
        raise MCPInvalidParamsError(f"Job not found: {job_id}")
    return {"job_id": job_id, "cancelled": bool(manager.cancel_job(job_id))}


def _tool_switch_asset(manager: Any, args: dict[str, Any]) -> Any:
    stage_id = _opt_str(args, "stage_id") or None
    asset_path = _opt_str(args, "asset_path") or None
    snapshot_id = _opt_str(args, "snapshot_id") or None
    activate = _opt_bool(args, "activate", default=True)
    assert activate is not None
    return manager.switch_asset(
        stage_id=stage_id,
        asset_path=asset_path,
        snapshot_id=snapshot_id,
        activate=activate,
    )


def _tool_create_ticket(manager: Any, args: dict[str, Any]) -> Any:
    note = _require_str(args, "note")
    stage_id = _opt_str(args, "stage_id") or None
    part = _opt_str(args, "part", default="Primary_Mesh") or "Primary_Mesh"
    pose = _opt_str(args, "pose")
    yaw = _opt_int(args, "yaw")
    pitch = _opt_int(args, "pitch")
    x = _opt_int(args, "x", minimum=2, maximum=98)
    y = _opt_int(args, "y", minimum=2, maximum=98)
    author = _opt_str(args, "author", default="mcp_agent") or "mcp_agent"

    payload: dict[str, Any] = {
        "note": note,
        "part": part,
        "author": author,
    }
    if stage_id is not None:
        payload["stage_id"] = stage_id
    if pose:
        payload["pose"] = pose
    if yaw is not None:
        payload["yaw"] = yaw
    if pitch is not None:
        payload["pitch"] = pitch
    if x is not None:
        payload["x"] = x
    if y is not None:
        payload["y"] = y
    return manager.add_ticket(payload)


def _tool_update_ticket(manager: Any, args: dict[str, Any]) -> Any:
    ticket_id = _require_str(args, "ticket_id")
    stage_id = _opt_str(args, "stage_id") or None

    patch: dict[str, Any] = {}
    if args.get("status") is not None:
        patch["status"] = _opt_str(args, "status", allow_empty=False)
    if args.get("resolution") is not None:
        patch["resolution"] = _opt_str(args, "resolution", allow_empty=True)
    if args.get("checked") is not None:
        patch["checked"] = _opt_bool(args, "checked")
    if args.get("note") is not None:
        patch["note"] = _opt_str(args, "note", allow_empty=False)

    if not patch:
        raise MCPInvalidParamsError(
            "At least one of 'status', 'resolution', 'checked', or 'note' must be provided"
        )
    return manager.update_ticket(stage_id, ticket_id, patch)


def _tool_pull_dispatch(manager: Any, args: dict[str, Any]) -> Any:
    stage_id = _opt_str(args, "stage_id") or None
    job_id = _opt_str(args, "job_id") or None
    ack = _opt_bool(args, "ack", default=False)
    assert ack is not None
    return manager.pull_dispatch(stage_id=stage_id, job_id=job_id, ack=ack)


def _tool_search_glossary(manager: Any, args: dict[str, Any]) -> Any:
    del manager
    query = _opt_str(args, "query", default="") or ""
    category = _opt_str(args, "category", default="") or ""
    domain = _opt_str(args, "domain", default="") or ""
    stage = _opt_str(args, "stage", default="") or ""
    limit = _opt_int(args, "limit", default=15, minimum=1, maximum=150)
    assert limit is not None
    return search_glossary(
        query=query,
        category=category,
        domain=domain,
        stage=stage,
        limit=limit,
    )


def _tool_list_mcp_activity(manager: Any, args: dict[str, Any]) -> Any:
    tool_name = _opt_str(args, "tool_name") or None
    status = _opt_str(args, "status") or None
    limit = _opt_int(args, "limit", default=20, minimum=1, maximum=100)
    assert limit is not None
    return manager.list_mcp_activity(limit=limit, tool_name=tool_name, status=status)


def _tool_register_turnaround(manager: Any, args: dict[str, Any]) -> Any:
    image_path = _require_str(args, "image_path")
    stage_id = _opt_str(args, "stage_id") or None
    breakdown_path = _opt_str(args, "breakdown_path", default="") or ""
    brief = _opt_str(args, "brief", default="") or ""
    pose_preset = _opt_str(args, "pose_preset", default="apose_40") or "apose_40"
    return manager.register_turnaround(
        stage_id=stage_id,
        image_path=image_path,
        breakdown_path=breakdown_path,
        brief=brief,
        pose_preset=pose_preset,
        source_kind="mcp_agent",
    )


def _tool_start_3d_generation(manager: Any, args: dict[str, Any]) -> Any:
    stage_id = _opt_str(args, "stage_id") or None
    provider = _opt_str(args, "provider", default="rodin_cli") or "rodin_cli"
    action = _opt_str(args, "action", default="generate") or "generate"
    raw_images = args.get("images")
    if raw_images is not None:
        if not isinstance(raw_images, list) or not all(isinstance(x, str) for x in raw_images):
            raise MCPInvalidParamsError("Parameter 'images' must be a list of file path strings")
        images = [x.strip() for x in raw_images if x.strip()]
    else:
        images = None
    prompt = _opt_str(args, "prompt", default="") or ""
    tier = _opt_str(args, "tier", default="Gen-2.5-High") or "Gen-2.5-High"
    mesh_mode = _opt_str(args, "mesh_mode", default="Raw") or "Raw"
    source_external_id = _opt_str(args, "source_external_id", default="") or ""
    dry_run = _opt_bool(args, "dry_run", default=True)
    sync = _opt_bool(args, "sync", default=False)
    assert dry_run is not None and sync is not None
    return manager.start_modeling_job(
        stage_id=stage_id,
        provider=provider,
        action=action,
        images=images,
        prompt=prompt,
        tier=tier,
        mesh_mode=mesh_mode,
        source_external_id=source_external_id,
        dry_run=dry_run,
        sync=sync,
    )


def _tool_list_skill_nodes(manager: Any, _args: dict[str, Any]) -> dict[str, Any]:
    return {"skills": manager.list_skill_nodes()}


def _tool_read_skill_node(manager: Any, args: dict[str, Any]) -> dict[str, Any]:
    skill_id = _require_str(args, "skill_id")
    raw_max = args.get("max_chars", 18000)
    if isinstance(raw_max, bool) or not isinstance(raw_max, int):
        raise MCPInvalidParamsError("Parameter 'max_chars' must be an integer")
    max_chars = max(1000, min(raw_max, 64000))
    return manager.read_skill_node(skill_id, max_chars=max_chars)


TOOL_HANDLERS: dict[str, Callable[[Any, dict[str, Any]], Any]] = {
    "studio_get_state": _tool_get_state,
    "studio_list_tickets": _tool_list_tickets,
    "studio_add_log": _tool_add_log,
    "studio_trigger_blender_preview": _tool_trigger_blender_preview,
    "studio_submit_candidate": _tool_submit_candidate,
    "studio_run_triage": _tool_run_triage,
    "studio_start_retopo": _tool_start_retopo,
    "studio_get_job_status": _tool_get_job_status,
    "studio_cancel_job": _tool_cancel_job,
    "studio_switch_asset": _tool_switch_asset,
    "studio_create_ticket": _tool_create_ticket,
    "studio_update_ticket": _tool_update_ticket,
    "studio_pull_dispatch": _tool_pull_dispatch,
    "studio_search_glossary": _tool_search_glossary,
    "studio_list_mcp_activity": _tool_list_mcp_activity,
    "studio_register_turnaround": _tool_register_turnaround,
    "studio_start_3d_generation": _tool_start_3d_generation,
    "studio_list_skill_nodes": _tool_list_skill_nodes,
    "studio_read_skill_node": _tool_read_skill_node,
}


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 Router
# ---------------------------------------------------------------------------


def handle_mcp_rpc(manager: Any, body: Any) -> dict[str, Any] | None:
    """Dispatch a single MCP JSON-RPC 2.0 request against ``manager``.

    Returns ``None`` for JSON-RPC 2.0 notifications (``notifications/*`` with no
    ``"id"`` key) so HTTP layers can respond with 204 No Content and stdio
    bridges stay silent.
    """
    if not isinstance(body, dict):
        return _rpc_error(None, -32600, "Invalid Request: body must be a JSON object")

    req_id = body.get("id")
    if body.get("jsonrpc") != "2.0":
        return _rpc_error(req_id, -32600, "Invalid Request: 'jsonrpc' must be '2.0'")

    method = body.get("method")
    if not isinstance(method, str) or not method.strip():
        return _rpc_error(req_id, -32600, "Invalid Request: 'method' must be a non-empty string")
    method = method.strip()

    is_notification = "id" not in body
    if is_notification and method.startswith("notifications/"):
        return None

    raw_params = body.get("params")
    if raw_params is None:
        params: dict[str, Any] = {}
    elif isinstance(raw_params, dict):
        params = raw_params
    else:
        return _rpc_error(req_id, -32602, "Invalid params: 'params' must be a JSON object")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": dict(SERVER_INFO),
                "capabilities": {"tools": {}},
            },
        }

    if method == "ping":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {},
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOL_SPECS},
        }

    if method == "tools/call":
        try:
            raw_name = params.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                raise MCPInvalidParamsError("Parameter 'name' must be a non-empty string")
            tool_name = raw_name.strip()

            raw_args = params.get("arguments")
            if raw_args is None:
                arguments: dict[str, Any] = {}
            elif isinstance(raw_args, dict):
                arguments = raw_args
            else:
                raise MCPInvalidParamsError("Parameter 'arguments' must be a JSON object")

            handler = TOOL_HANDLERS.get(tool_name)
            if handler is None:
                raise MCPToolNotFoundError(f"Unknown tool: {tool_name}")

            unknown = sorted(set(arguments) - _TOOL_ALLOWED_KEYS[tool_name])
            if unknown:
                raise MCPInvalidParamsError(
                    f"Unknown parameter(s) for '{tool_name}': {', '.join(unknown)}"
                )

            data = handler(manager, arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(data, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            }
        except MCPToolNotFoundError as exc:
            return _rpc_error(req_id, -32601, _exc_message(exc))
        except (MCPInvalidParamsError, KeyError, ValueError) as exc:
            return _rpc_error(req_id, -32602, _exc_message(exc))
        except Exception as exc:
            return _rpc_error(req_id, -32000, _exc_message(exc))

    return _rpc_error(req_id, -32601, f"Unsupported MCP method: {method}")
