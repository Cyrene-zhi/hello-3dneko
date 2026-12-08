"""Hello 3DNeko Studio — Lightweight, zero-dependency local web workbench & MCP hub.

Features:
  1. Headless Blender bridge (strict Apache-2.0 <-> GPL subprocess isolation; zero bpy import).
  2. Real BYOA (Bring Your Own Agent) engine: auto-detects installed CLIs
     (codex / claude / gemini), supports custom user-defined CLI/MCP agents,
     real subprocess streaming + cancellation, and a built-in MCP JSON-RPC 2.0 endpoint.
  3. Live Server-Sent Events (SSE) log & state sync + visual pin ticket queue +
     human-in-the-loop approval gate.
"""

from __future__ import annotations

import copy
import json
import os as os  # Retain the parser's compatibility patch path.
import queue
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from pipeline.asset_triage import triage_asset
from pipeline.config import DEFAULT_BLENDER_EXE, DEFAULT_HYPER3D_CMD, REPO_ROOT, now_iso, require_blender
from pipeline.guards import CircuitBreaker, PaidCallGuardError, redact_secrets
from pipeline.modeling_providers import (
    ModelingRequest,
    get_modeling_provider,
    probe_modeling_providers,
)
from pipeline.studio_agents import (
    _builtin_agents,
    _dedupe_models as _dedupe_models,
    _detect_cli as _detect_cli,
    _probe_local_models,
    _sanitize_exe_label,
    ping_agent as _ping_agent,
)
from pipeline.studio_http import SAFE_NAME_RE, UI_HTML_PATH, make_handler as _make_handler
from pipeline.studio_skills import (
    build_skill_repair_instruction,
    list_skill_nodes,
    read_skill_document,
)
from pipeline.studio_jobs import (
    ALLOWED_ASSET_SUFFIXES as ALLOWED_ASSET_SUFFIXES,
    ALLOWED_PYMESHLAB_OPERATIONS as ALLOWED_PYMESHLAB_OPERATIONS,
    JOB_LOG_LINE_MAX_CHARS as JOB_LOG_LINE_MAX_CHARS,
    JOB_LOG_TAIL_LIMIT as JOB_LOG_TAIL_LIMIT,
    PREVIEW_WORKER_SCRIPT,
    StageEditError,
    StudioJobs,
    _append_job_log_locked,
    _build_retopo_cmd as _build_retopo_cmd,
    _check_int_param as _check_int_param,
    _check_ratio_param as _check_ratio_param,
    _extract_json_from_text as _extract_json_from_text,
    _popen_session_kwargs,
    _safe_run as _safe_run,
    _summarize_triage_profile as _summarize_triage_profile,
    _terminate_process_tree as _terminate_process_tree,
    _validate_asset_path,
)
from pipeline.studio_mcp_tools import (
    DEFAULT_RETOPO_MAX_FACES as DEFAULT_RETOPO_MAX_FACES,
    DEFAULT_RETOPO_MIN_FACES as DEFAULT_RETOPO_MIN_FACES,
    PYMESHLAB_OPERATIONS as PYMESHLAB_OPERATIONS,
    TICKET_STATUSES,
    handle_mcp_rpc as _dispatch_mcp_rpc,
    inspect_retopo_progress,
)
from pipeline.studio_turnaround import (
    POSE_PRESETS as TURNAROUND_POSE_PRESETS,
    build_turnaround_prompt,
    generate_turnaround_openai_compat,
    ingest_turnaround_sheet,
)

SNAPSHOT_JOB_LOG_TAIL_LIMIT = 5
STAGE_TITLE_LIMIT = 40
STAGE_NOTE_LIMIT = 300
_MCP_READ_ONLY_TOOLS = frozenset(
    {
        "studio_get_state",
        "studio_list_tickets",
        "studio_get_job_status",
        "studio_search_glossary",
        "studio_list_mcp_activity",
    }
)


def _infer_job_category(kind: str) -> str:
    if kind in ("blender_preview", "triage", "retopo"):
        return "blender_geom"
    if kind in ("turnaround_2d", "turnaround_slice"):
        return "turnaround_2d"
    if kind in ("ai_3d_generate", "ai_3d_api", "rodin_3d"):
        return "ai_3d_api"
    return "agent_dispatch"


def _infer_job_provider(job: dict[str, Any]) -> str:
    if job.get("provider"):
        return str(job["provider"])
    kind = str(job.get("kind") or "")
    if kind in ("blender_preview", "triage", "retopo"):
        return "blender"
    if job.get("agent_id"):
        return str(job["agent_id"])
    return kind or "studio"


def _summarize_compact(value: Any, limit: int = 180) -> str:
    try:
        raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        raw = str(value)
    cleaned = redact_secrets(raw)
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 3] + "..."


def _split_cli(raw_cmd: str) -> list[str]:
    if os.name != "nt":
        return shlex.split(raw_cmd)
    tokens = shlex.split(raw_cmd, posix=False)
    cleaned: list[str] = []
    for tok in tokens:
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
            cleaned.append(tok[1:-1])
        else:
            cleaned.append(tok)
    return cleaned


def _blank_stage(
    sid: str,
    short: str,
    *,
    label: str = "",
    title: str = "",
    note: str = "",
    kind: str = "mesh_qc",
) -> dict[str, Any]:
    if kind == "concept_2d":
        metrics = [
            {"label": "3 Views", "val": "-", "ref": "Target 3", "ok": True},
            {"label": "White BG", "val": "-", "ref": ">= 35%", "ok": True},
            {"label": "Align Drift", "val": "-", "ref": "<= 8% H", "ok": True},
            {"label": "3D Ready", "val": "Pending", "ref": "Slice & Gate", "ok": True},
        ]
        gates = [
            {"text": "3 orthogonal views sliced on clean #FFFFFF background", "ok": False},
            {"text": "Proportions, silhouette, and 40-deg A-pose approved for 3D modeling", "ok": False},
        ]
    elif kind == "model_3d":
        metrics = [
            {"label": "Provider", "val": "-", "ref": "BYOK 3D API", "ok": True},
            {"label": "External ID", "val": "-", "ref": "Idempotent", "ok": True},
            {"label": "Mesh Faces", "val": "-", "ref": "Run Blender", "ok": True},
            {"label": "Non-Manifold", "val": "-", "ref": "Target 0", "ok": True},
        ]
        gates = [
            {"text": "AI 3D mesh downloaded and inspected in headless Blender", "ok": False},
            {"text": "Base proportions & part separation approved for topology cleanup", "ok": False},
        ]
    else:
        metrics = [
            {"label": "Mesh Faces", "val": "-", "ref": "Run Blender", "ok": True},
            {"label": "Quad Ratio", "val": "-", "ref": "≥ 95.0%", "ok": True},
            {"label": "Non-Manifold", "val": "-", "ref": "Target 0", "ok": True},
            {"label": "Render Engine", "val": "-", "ref": "Cycles", "ok": True},
        ]
        gates = [
            {"text": "Headless Blender preview & mesh telemetry verified", "ok": False},
            {"text": "Visual inspection & geometry gates approved", "ok": False},
        ]
    return {
        "id": sid,
        "short": short,
        "label": label,
        "title": title or short,
        "note": note,
        "kind": kind,
        "asset_path": "",
        "status": "pending",
        "status_text": "待处理",
        "default_yaw": 24,
        "default_pitch": 12,
        "default_pose": "rest",
        "metrics": metrics,
        "snapshots": [],
        "tickets": [],
        "gate_checks": gates,
        "latest_render": None,
        "latest_triage": None,
        "turnaround_bundle": None,
    }


def _stage_log_label(stage: dict[str, Any]) -> str:
    note = str(stage.get("note") or "")
    title = str(stage.get("title") or stage.get("short") or stage.get("id") or "")
    return f"{title} ({note})" if note else title


def _stage_edits(body: dict[str, Any], *, creating: bool = False) -> dict[str, str]:
    if not isinstance(body, dict):
        raise StageEditError("stageEditInvalid")
    changes: dict[str, str] = {}
    if creating or "title" in body:
        title = body.get("title", body.get("name") if creating else None)
        if not isinstance(title, str) or not title.strip():
            raise StageEditError("stageTitleRequired")
        title = title.strip()
        if len(title) > STAGE_TITLE_LIMIT:
            raise StageEditError("stageTitleTooLong")
        changes["title"] = title
    if "note" in body:
        note = body["note"]
        if not isinstance(note, str):
            raise StageEditError("stageEditInvalid")
        note = note.strip()
        if len(note) > STAGE_NOTE_LIMIT:
            raise StageEditError("stageNoteTooLong")
        changes["note"] = note
    if not changes or any(re.search(r"[\ud800-\udfff]", value) for value in changes.values()):
        raise StageEditError("stageEditInvalid")
    return changes


def _stage_has_records(stage: dict[str, Any]) -> bool:
    if (
        stage.get("tickets")
        or stage.get("latest_render") is not None
        or stage.get("latest_triage") is not None
        or stage.get("turnaround_bundle") is not None
        or stage.get("snapshots")
        or stage.get("status", "pending") != "pending"
        or any(check.get("ok") for check in stage.get("gate_checks", []))
        or str(stage.get("asset_path", "")).strip()
    ):
        return True
    kind = stage.get("kind", "mesh_qc")
    for metric in stage.get("metrics", []):
        val = metric.get("val")
        if val in ("", "-"):
            continue
        if kind == "concept_2d" and metric.get("label") == "3D Ready" and val == "Pending":
            continue
        return True
    return False


def _default_stages() -> dict[str, dict[str, Any]]:
    return {
        "s1": _blank_stage("s1", "S1", kind="mesh_qc"),
        "s2": _blank_stage("s2", "S2", kind="mesh_qc"),
        "s3": _blank_stage("s3", "S3", kind="mesh_qc"),
    }


def _lifecycle_stages() -> dict[str, dict[str, Any]]:
    return {
        "s0_2d": _blank_stage("s0_2d", "2D", label="三视图定型", title="2D 三视图定型", kind="concept_2d"),
        "s1_gen": _blank_stage("s1_gen", "Gen", label="AI 3D 生成", title="AI 3D 建模生成", kind="model_3d"),
        "s2_mesh": _blank_stage("s2_mesh", "Mesh", label="拓扑与清理", title="几何重拓扑与清理", kind="mesh_qc"),
        "s3_tex": _blank_stage("s3_tex", "Tex", label="UV 与材质", title="UV 烘焙与高清精修", kind="texture_polish"),
        "s4_qc": _blank_stage("s4_qc", "QC", label="绑定与终验", title="绑骨物理与导出终验", kind="export_qc"),
    }


class StudioStateManager(StudioJobs):
    """Thread-safe state, headless Blender runner, BYOA dispatcher, and SSE broadcaster."""

    def __init__(self, workspace_dir: Path, blender_exe: str = DEFAULT_BLENDER_EXE) -> None:
        self.workspace_dir = workspace_dir.resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        (self.workspace_dir / "renders").mkdir(parents=True, exist_ok=True)
        self.state_file = self.workspace_dir / "studio_state.json"
        self.jobs_file = self.workspace_dir / "studio_jobs.json"
        self.secrets_file = self.workspace_dir / ".studio_secrets.json"
        self._vault_keys: set[str] = set()
        self.breaker = CircuitBreaker(self.workspace_dir / ".circuit_breaker.json")
        self.blender_exe = blender_exe

        self._lock = threading.RLock()
        self._sse_clients: list[queue.Queue[dict[str, Any]]] = []
        self._active_procs: dict[str, subprocess.Popen[str]] = {}

        self.stages: dict[str, dict[str, Any]] = _default_stages()
        self.next_stage_number: int = 4
        self.workflow_preset: str = "classic_3"
        self.active_stage: str = "s1"
        self.custom_agents: list[dict[str, Any]] = []
        self.active_agent: str = "mcp_bridge"
        self.active_models: dict[str, str] = {}
        self.active_efforts: dict[str, str] = {}
        self.lang: str = "zh"
        self.onboarding_completed: bool = False
        self.mcp_dispatch_hold: bool = False
        self.graph_layout: dict[str, Any] = {
            "nodes": {},
            "custom_nodes": [],
            "node_ports": {},
            "edges": [],
            "edges_customized": False,
            "custom_edges": [],
        }
        self.logs: list[dict[str, Any]] = []
        self.mcp_activity: list[dict[str, Any]] = []
        self.mcp_queue: list[dict[str, Any]] = []
        self.jobs: dict[str, dict[str, Any]] = {}
        self.last_handshake: dict[str, Any] | None = None
        self.blender_info: dict[str, Any] = self._initial_blender_status()

        self._load_workspace_secrets()
        self._load_persisted()
        self._load_persisted_jobs()
        self.add_log("BOOT", "Hello 3DNeko Studio 后端已启动（零第三方 Web 依赖 · MIT/GPL 跨进程隔离）")

    def _initial_blender_status(self) -> dict[str, Any]:
        try:
            resolved = require_blender(self.blender_exe)
            return {
                "available": True,
                "executable_label": _sanitize_exe_label(resolved),
                "version": "pending_probe",
                "cycles_device": "AUTO",
                "probed": False,
                "last_probe_at": None,
            }
        except FileNotFoundError as exc:
            return {
                "available": False,
                "executable_label": "not configured",
                "version": str(exc),
                "cycles_device": "NONE",
                "probed": False,
                "last_probe_at": None,
            }

    def _load_persisted(self) -> None:
        if not self.state_file.is_file():
            return
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            if raw.get("workflow_preset") in ("classic_3", "lifecycle_5"):
                self.workflow_preset = str(raw["workflow_preset"])
                if self.workflow_preset == "lifecycle_5":
                    self.stages = _lifecycle_stages()
                    self.active_stage = "s0_2d"
            preset_defaults = _lifecycle_stages() if self.workflow_preset == "lifecycle_5" else _default_stages()
            saved_stages = raw.get("stages")
            if isinstance(saved_stages, dict):
                restored: dict[str, dict[str, Any]] = {}
                for sid, sdata in saved_stages.items():
                    if not isinstance(sid, str) or not SAFE_NAME_RE.fullmatch(sid) or not isinstance(sdata, dict):
                        continue
                    preset_base = preset_defaults.get(sid)
                    short = sdata.get("short")
                    if not isinstance(short, str) or not short:
                        short = preset_base["short"] if preset_base else sid.upper()
                    stage = _blank_stage(
                        sid,
                        short,
                        label=preset_base["label"] if preset_base else "",
                        title=preset_base["title"] if preset_base else "",
                        kind=preset_base["kind"] if preset_base else "mesh_qc",
                    )
                    for key in stage.keys() - {"id", "short"}:
                        if key in sdata and (
                            key in ("latest_render", "latest_triage", "turnaround_bundle")
                            or isinstance(sdata[key], type(stage[key]))
                        ):
                            stage[key] = sdata[key]
                    raw_tickets = stage.get("tickets")
                    if isinstance(raw_tickets, list):
                        normalized_tickets: list[dict[str, Any]] = []
                        for tk in raw_tickets:
                            if not isinstance(tk, dict):
                                continue
                            item = dict(tk)
                            created = str(item.get("created_at") or now_iso())
                            item["created_at"] = created
                            if item.get("status") not in TICKET_STATUSES:
                                item["status"] = "open"
                            if item.get("resolution") is None:
                                item["resolution"] = ""
                            else:
                                item["resolution"] = str(item["resolution"])
                            if not item.get("author"):
                                item["author"] = "user"
                            if not item.get("updated_at"):
                                item["updated_at"] = created
                            item.setdefault("checked", True)
                            normalized_tickets.append(item)
                        stage["tickets"] = normalized_tickets
                    restored[sid] = stage
                if restored:
                    self.stages = restored
            stage_numbers = (
                int(match[1])
                for stage in self.stages.values()
                for value in (stage["id"], stage["short"])
                if (match := re.fullmatch(r"[sS]([0-9]+)", value))
            )
            saved_next = raw.get("next_stage_number")
            self.next_stage_number = max(
                4,
                max(stage_numbers, default=3) + 1,
                saved_next if type(saved_next) is int else 4,
            )
            if isinstance(raw.get("active_stage"), str) and raw["active_stage"] in self.stages:
                self.active_stage = raw["active_stage"]
            else:
                self.active_stage = next(iter(self.stages))
            if isinstance(raw.get("active_agent"), str):
                self.active_agent = raw["active_agent"]
            if isinstance(raw.get("active_models"), dict):
                self.active_models = {str(k): str(v) for k, v in raw["active_models"].items()}
            if isinstance(raw.get("active_efforts"), dict):
                self.active_efforts = {str(k): str(v) for k, v in raw["active_efforts"].items()}
            if raw.get("lang") in ("zh", "en"):
                self.lang = raw["lang"]
            if isinstance(raw.get("onboarding_completed"), bool):
                self.onboarding_completed = raw["onboarding_completed"]
            if isinstance(raw.get("mcp_dispatch_hold"), bool):
                self.mcp_dispatch_hold = raw["mcp_dispatch_hold"]
            if isinstance(raw.get("graph_layout"), dict):
                self.graph_layout = self._sanitize_graph_layout(raw["graph_layout"], merge_existing=False)
            if isinstance(raw.get("custom_agents"), list):
                self.custom_agents = raw["custom_agents"]
        except Exception:
            pass

    def _save_persisted(self) -> None:
        payload = {
            "updated_at": now_iso(),
            "workflow_preset": self.workflow_preset,
            "active_stage": self.active_stage,
            "next_stage_number": self.next_stage_number,
            "active_agent": self.active_agent,
            "active_models": self.active_models,
            "active_efforts": self.active_efforts,
            "lang": self.lang,
            "onboarding_completed": self.onboarding_completed,
            "mcp_dispatch_hold": self.mcp_dispatch_hold,
            "graph_layout": self.graph_layout,
            "custom_agents": self.custom_agents,
            "stages": self.stages,
        }
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_file)

    def _load_persisted_jobs(self) -> None:
        if not self.jobs_file.is_file():
            return
        try:
            raw = json.loads(self.jobs_file.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return
            for item in raw[-40:]:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                job = copy.deepcopy(item)
                # Jobs left "running" from a previous process without an active thread become recoverable/interrupted.
                if job.get("status") == "running":
                    if job.get("external_id"):
                        job["status"] = "interrupted_recoverable"
                    else:
                        job["status"] = "interrupted"
                self.jobs[str(job["id"])] = job
        except Exception:
            pass

    def _save_persisted_jobs(self) -> None:
        try:
            items = [self._sanitize_job(j, compact_log_limit=20) for j in list(self.jobs.values())[-40:]]
            tmp = self.jobs_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.jobs_file)
        except OSError:
            pass

    def get_circuit_breaker_status(self) -> dict[str, Any]:
        state = self.breaker._load()
        failures = int(state.get("consecutive_failures", 0))
        now = time.time()
        cutoff = now - self.breaker.window_seconds
        recent = [float(t) for t in state.get("call_timestamps", []) if float(t) >= cutoff]
        return {
            "consecutive_failures": failures,
            "max_consecutive_failures": self.breaker.max_consecutive_failures,
            "recent_calls": len(recent),
            "max_calls_in_window": self.breaker.max_calls_in_window,
            "window_seconds": self.breaker.window_seconds,
            "tripped": failures >= self.breaker.max_consecutive_failures or len(recent) >= self.breaker.max_calls_in_window,
        }

    def reset_circuit_breaker(self) -> dict[str, Any]:
        self.breaker._save({"consecutive_failures": 0, "call_timestamps": []})
        status = self.get_circuit_breaker_status()
        self.add_log("GUARD", "人工已复位付费接口熔断器")
        self.broadcast("state", self.snapshot_state())
        return status

    def set_mcp_dispatch_hold(self, hold: bool) -> dict[str, Any]:
        with self._lock:
            self.mcp_dispatch_hold = bool(hold)
            self._save_persisted()
        self.add_log("MCP-HOLD", "已开启 MCP 派发暂停（外部写操作拦截）" if self.mcp_dispatch_hold else "已恢复 MCP 正常派发")
        snap = self.snapshot_state()
        self.broadcast("state", snap)
        return {"mcp_dispatch_hold": self.mcp_dispatch_hold, "state": snap}

    def _sanitize_port_list(self, raw_ports: Any, fallback_prefix: str) -> list[dict[str, Any]]:
        if not isinstance(raw_ports, list):
            return []
        allowed_kinds = {"any", "prompt", "image", "mesh", "json", "control"}
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for idx, item in enumerate(raw_ports[:12]):
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id") or f"{fallback_prefix}_{idx}").strip()[:32]
            if not pid or pid in seen:
                continue
            seen.add(pid)
            label = str(item.get("label") or pid).strip()[:28] or pid
            kind = str(item.get("kind") or "any").strip().lower()
            if kind not in allowed_kinds:
                kind = "any"
            out.append({
                "id": pid,
                "label": label,
                "kind": kind,
                "custom": bool(item.get("custom", False)),
            })
        return out

    def _sanitize_graph_layout(self, body: dict[str, Any], *, merge_existing: bool) -> dict[str, Any]:
        base = copy.deepcopy(self.graph_layout) if merge_existing else {
            "nodes": {},
            "custom_nodes": [],
            "node_ports": {},
            "edges": [],
            "edges_customized": False,
            "custom_edges": [],
        }

        nodes_in = body.get("nodes")
        if isinstance(nodes_in, dict):
            cleaned_nodes: dict[str, dict[str, int]] = {}
            for nid, pos in list(nodes_in.items())[:64]:
                if isinstance(pos, dict) and isinstance(pos.get("x"), (int, float)) and isinstance(pos.get("y"), (int, float)):
                    cleaned_nodes[str(nid)[:40]] = {
                        "x": int(round(max(-1000, min(4000, float(pos["x"]))))),
                        "y": int(round(max(-800, min(3000, float(pos["y"]))))),
                    }
            base["nodes"] = cleaned_nodes

        cnodes_in = body.get("custom_nodes")
        if isinstance(cnodes_in, list):
            cleaned_cnodes: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for item in cnodes_in[:48]:
                if not isinstance(item, dict):
                    continue
                cid = str(item.get("id") or "").strip()[:40]
                if not cid or cid in seen_ids:
                    continue
                seen_ids.add(cid)
                accent = str(item.get("accent") or "#38bdf8").strip()
                if not re.fullmatch(r"#[0-9a-fA-F]{3,8}", accent):
                    accent = "#38bdf8"
                cleaned_cnodes.append({
                    "id": cid,
                    "code": (str(item.get("code") or "C").strip()[:12] or "C"),
                    "title": (str(item.get("title") or "Custom Node").strip()[:64] or "Custom Node"),
                    "category": str(item.get("category") or "custom").strip()[:24],
                    "accent": accent,
                    "endpoint": str(item.get("endpoint") or "").strip()[:160],
                    "note": str(item.get("note") or "").strip()[:160],
                    "skill_id": str(item.get("skill_id") or "").strip()[:48],
                    "cli_template": str(item.get("cli_template") or "").strip()[:200],
                })
            base["custom_nodes"] = cleaned_cnodes

        ports_in = body.get("node_ports")
        if isinstance(ports_in, dict):
            cleaned_ports: dict[str, dict[str, list[dict[str, Any]]]] = {}
            for nid, pconf in list(ports_in.items())[:64]:
                if not isinstance(pconf, dict):
                    continue
                key = str(nid).strip()[:40]
                if not key:
                    continue
                cleaned_ports[key] = {
                    "inputs": self._sanitize_port_list(pconf.get("inputs"), "in"),
                    "outputs": self._sanitize_port_list(pconf.get("outputs"), "out"),
                }
            base["node_ports"] = cleaned_ports

        if isinstance(body.get("edges_customized"), bool):
            base["edges_customized"] = body["edges_customized"]

        edges_full = body.get("edges")
        if isinstance(edges_full, list):
            cleaned_full: list[dict[str, Any]] = []
            seen_edges: set[tuple[str, str, str, str]] = set()
            for idx, edge in enumerate(edges_full[:160]):
                if not isinstance(edge, dict):
                    continue
                src = str(edge.get("from") or "").strip()[:40]
                dst = str(edge.get("to") or "").strip()[:40]
                if not src or not dst or src == dst:
                    continue
                src_port = str(edge.get("fromPort") or edge.get("from_port") or "out_0").strip()[:32]
                dst_port = str(edge.get("toPort") or edge.get("to_port") or "in_0").strip()[:32]
                sig = (src, src_port, dst, dst_port)
                if sig in seen_edges:
                    continue
                seen_edges.add(sig)
                cleaned_full.append({
                    "id": str(edge.get("id") or f"e_{idx}_{src}_{dst}")[:64],
                    "from": src,
                    "fromPort": src_port,
                    "to": dst,
                    "toPort": dst_port,
                    "label": str(edge.get("label") or "").strip()[:32],
                    "loop": bool(edge.get("loop", False)),
                    "custom": bool(edge.get("custom", True)),
                })
            base["edges"] = cleaned_full

        edges_in = body.get("custom_edges")
        if isinstance(edges_in, list):
            cleaned_edges: list[dict[str, str]] = []
            for edge in edges_in[:64]:
                if isinstance(edge, dict) and edge.get("from") and edge.get("to") and edge["from"] != edge["to"]:
                    item: dict[str, str] = {
                        "from": str(edge["from"])[:40],
                        "to": str(edge["to"])[:40],
                    }
                    if edge.get("fromPort"):
                        item["fromPort"] = str(edge["fromPort"])[:32]
                    if edge.get("toPort"):
                        item["toPort"] = str(edge["toPort"])[:32]
                    cleaned_edges.append(item)
            base["custom_edges"] = cleaned_edges

        return base

    def save_graph_layout(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.graph_layout = self._sanitize_graph_layout(body, merge_existing=True)
            self._save_persisted()
            out = copy.deepcopy(self.graph_layout)
        self.broadcast("state", self.snapshot_state())
        return out

    def list_mcp_activity(
        self,
        *,
        limit: int = 30,
        tool_name: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        cap = max(1, min(int(limit), 100))
        t_filter = str(tool_name or "").strip()
        s_filter = str(status or "").strip()
        with self._lock:
            items = list(self.mcp_activity)
            hold = self.mcp_dispatch_hold
            running_jobs = sum(1 for j in self.jobs.values() if j.get("status") == "running")
        if t_filter:
            items = [x for x in items if x.get("tool_name") == t_filter]
        if s_filter:
            items = [x for x in items if x.get("status") == s_filter]
        return {
            "mcp_dispatch_hold": hold,
            "running_jobs": running_jobs,
            "total": len(items),
            "items": copy.deepcopy(items[:cap]),
        }

    def list_agents(self) -> list[dict[str, Any]]:
        builtins = _builtin_agents()
        customs = []
        for item in self.custom_agents:
            cmd = str(item.get("command", "")).strip()
            avail = True
            if item.get("kind") == "cli":
                parts = _split_cli(cmd)
                first = parts[0] if parts else ""
                avail = bool(first and (Path(first).is_file() or shutil.which(first)))
            customs.append({**item, "builtin": False, "available": avail})
        return builtins + customs

    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        for ag in self.list_agents():
            if ag["id"] == agent_id:
                return ag
        return None

    def register_sse(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=200)
        with self._lock:
            self._sse_clients.append(q)
        return q

    def unregister_sse(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if q in self._sse_clients:
                self._sse_clients.remove(q)

    def broadcast(self, event: str, data: dict[str, Any]) -> None:
        packet = {"event": event, "data": data}
        with self._lock:
            dead = []
            for q in self._sse_clients:
                try:
                    q.put_nowait(packet)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._sse_clients.remove(q)

    def add_log(self, tag: str, msg: str) -> dict[str, Any]:
        entry = {"ts": time.strftime("%H:%M:%S"), "tag": tag, "msg": msg}
        with self._lock:
            self.logs.insert(0, entry)
            self.logs = self.logs[:150]
        self.broadcast("log", entry)
        return entry

    def _sanitize_job(self, job: dict[str, Any], *, compact_log_limit: int | None = None) -> dict[str, Any]:
        cleaned = {k: copy.deepcopy(v) for k, v in job.items() if k != "proc"}
        if compact_log_limit is not None and isinstance(cleaned.get("log_tail"), list):
            cleaned["log_tail"] = cleaned["log_tail"][-compact_log_limit:]
        kind = str(cleaned.get("kind") or "job")
        cleaned.setdefault("category", _infer_job_category(kind))
        cleaned.setdefault("provider", _infer_job_provider(cleaned))
        cleaned.setdefault("source", "ui")
        cleaned.setdefault("external_id", "")
        if "progress" not in cleaned or not isinstance(cleaned.get("progress"), dict):
            st = str(cleaned.get("status") or "queued")
            pct = 100 if st in ("completed", "delivered") else (0 if st in ("queued", "failed", "cancelled") else 35)
            cleaned["progress"] = {"phase": st, "percent": pct, "detail": ""}
        return cleaned

    def snapshot_state(self) -> dict[str, Any]:
        with self._lock:
            agents = self.list_agents()
            if not any(a["id"] == self.active_agent for a in agents):
                self.active_agent = "mcp_bridge"
            return {
                "workflow_preset": self.workflow_preset,
                "active_stage": self.active_stage,
                "active_agent": self.active_agent,
                "active_models": copy.deepcopy(self.active_models),
                "active_efforts": copy.deepcopy(self.active_efforts),
                "lang": self.lang,
                "onboarding_completed": self.onboarding_completed,
                "onboarding_checks": self._onboarding_checks(),
                "blender": copy.deepcopy(self.blender_info),
                "agents": copy.deepcopy(agents),
                "stages": copy.deepcopy(self.stages),
                "turnaround_presets": copy.deepcopy(TURNAROUND_POSE_PRESETS),
                "modeling_providers": self.list_modeling_providers(),
                "credentials_summary": self.get_credentials_summary(),
                "skill_nodes": self.list_skill_nodes(),
                "logs": copy.deepcopy(self.logs[:60]),
                "mcp_queue_len": len(self.mcp_queue),
                "mcp_dispatch_hold": self.mcp_dispatch_hold,
                "mcp_activity": copy.deepcopy(self.mcp_activity[:30]),
                "graph_layout": copy.deepcopy(self.graph_layout),
                "circuit_breaker": self.get_circuit_breaker_status(),
                "last_handshake": copy.deepcopy(self.last_handshake),
                "active_jobs": [
                    self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
                    for job in list(self.jobs.values())[-16:]
                ],
            }

    def _onboarding_checks(self) -> dict[str, bool]:
        blender_ok = bool(self.blender_info.get("available") and self.blender_info.get("probed"))
        agent_ok = bool(self.last_handshake and self.last_handshake.get("ok"))
        return {
            "blender_ok": blender_ok,
            "agent_ok": agent_ok,
            "ready": blender_ok and agent_ok,
        }

    def set_preferences(
        self,
        lang: str | None = None,
        agent_id: str | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if lang in ("zh", "en"):
                self.lang = lang
            target = agent_id or self.active_agent
            if model is not None:
                cleaned = str(model).strip()
                if cleaned:
                    self.active_models[target] = cleaned
                else:
                    self.active_models.pop(target, None)
            if effort is not None:
                eff = str(effort).strip().lower()
                if eff in ("low", "medium", "high", "xhigh", "max"):
                    self.active_efforts[target] = eff
                else:
                    self.active_efforts.pop(target, None)
            self._save_persisted()
        if model is not None:
            self.add_log("MODEL", f"已设置 {target} 模型 -> {self.active_models.get(target) or 'default'}")
        if effort is not None:
            self.add_log("EFFORT", f"已设置 {target} 思考强度 -> {self.active_efforts.get(target) or 'auto'}")
        self.broadcast("state", self.snapshot_state())
        return self.snapshot_state()

    def complete_onboarding(self) -> dict[str, Any]:
        with self._lock:
            checks = self._onboarding_checks()
            if not checks["ready"]:
                missing = []
                if not checks["blender_ok"]:
                    missing.append("Headless Blender probe")
                if not checks["agent_ok"]:
                    missing.append("Agent / MCP handshake")
                raise ValueError(f"Deployment checks incomplete ({', '.join(missing)}). Complete all checks before continuing.")
            self.onboarding_completed = True
            self._save_persisted()
        self.add_log("SETUP", "首次部署门禁全部通过，已解锁进入 Hello 3DNeko Studio 工作台")
        self.broadcast("state", self.snapshot_state())
        return self.snapshot_state()

    def reset_onboarding(self) -> dict[str, Any]:
        with self._lock:
            self.onboarding_completed = False
            self._save_persisted()
        self.broadcast("state", self.snapshot_state())
        return self.snapshot_state()

    def _inject_model_flag(self, agent_id: str, argv: list[str]) -> list[str]:
        out = list(argv)
        model = self.active_models.get(agent_id, "").strip()
        effort = self.active_efforts.get(agent_id, "").strip().lower()

        if model and not model.startswith("auto") and model != "any-external-model":
            if "--model" not in out and "-m" not in out:
                if agent_id == "codex_cli" and len(out) >= 2 and out[1] == "exec":
                    out = [out[0], out[1], "--model", model, *out[2:]]
                elif agent_id in ("claude_cli", "gemini_cli"):
                    out = [out[0], "--model", model, *out[1:]]

        if effort in ("low", "medium", "high", "xhigh", "max"):
            if agent_id == "codex_cli" and len(out) >= 2 and out[1] == "exec":
                codex_eff = "xhigh" if effort == "max" else effort
                out = [out[0], out[1], "-c", f"model_reasoning_effort={codex_eff}", *out[2:]]
            elif agent_id == "claude_cli" and "--effort" not in out:
                claude_eff = "max" if effort == "xhigh" else effort
                out = [out[0], "--effort", claude_eff, *out[1:]]
        return out

    # --- Mutations ---
    def create_stage(self, body: dict[str, Any]) -> dict[str, Any]:
        changes = _stage_edits(body, creating=True)
        with self._lock:
            used_shorts = {stage["short"].upper() for stage in self.stages.values()}
            number = self.next_stage_number
            while f"s{number}" in self.stages or f"S{number}" in used_shorts:
                number += 1
            stage = _blank_stage(f"s{number}", f"S{number}")
            stage.update(changes)
            self.stages[stage["id"]] = stage
            previous_number = self.next_stage_number
            self.next_stage_number = number + 1
            try:
                self._save_persisted()
            except OSError:
                del self.stages[stage["id"]]
                self.next_stage_number = previous_number
                raise
            self.add_log("STAGE", f"新增阶段: {_stage_log_label(stage)}")
            self.broadcast("state", self.snapshot_state())
            return dict(stage)

    def update_stage(self, stage_id: str, body: dict[str, Any]) -> dict[str, Any]:
        changes = _stage_edits(body)
        with self._lock:
            if stage_id not in self.stages:
                raise StageEditError("stageNotFound")
            stage = self.stages[stage_id]
            previous = {key: stage.get(key) for key in changes}
            stage.update(changes)
            try:
                self._save_persisted()
            except OSError:
                stage.update(previous)
                raise
            self.add_log("STAGE", f"更新阶段: {_stage_log_label(stage)}")
            self.broadcast("state", self.snapshot_state())
            return dict(stage)

    def delete_stage(self, stage_id: str) -> dict[str, str]:
        with self._lock:
            stage = self.stages.get(stage_id)
            if stage is None:
                raise StageEditError("stageNotFound")
            if len(self.stages) <= 1:
                raise StageEditError("stageDeleteLast")
            if any(
                job.get("stage_id") == stage_id
                and (job.get("status") in {"queued", "running", "waiting_mcp_consumer", "claimed"} or jid in self._active_procs)
                for jid, job in self.jobs.items()
            ) or any(
                ((item.get("payload") or {}).get("stage_id") or item.get("stage_id")) == stage_id
                for item in self.mcp_queue
            ):
                raise StageEditError("stageDeleteBusy")
            if _stage_has_records(stage):
                raise StageEditError("stageDeleteHasRecords")
            previous_stages, previous_active = self.stages, self.active_stage
            self.stages = {sid: entry for sid, entry in previous_stages.items() if sid != stage_id}
            if self.active_stage == stage_id:
                self.active_stage = next(iter(self.stages))
            try:
                self._save_persisted()
            except OSError:
                self.stages, self.active_stage = previous_stages, previous_active
                raise
            self.add_log("STAGE", f"删除阶段: {_stage_log_label(stage)}")
            self.broadcast("state", self.snapshot_state())
            return {"deleted": stage_id, "active_stage": self.active_stage}

    def select_stage(self, stage_id: str) -> dict[str, Any]:
        with self._lock:
            if stage_id not in self.stages:
                raise KeyError(f"Unknown stage: {stage_id}")
            self.active_stage = stage_id
            self._save_persisted()
        self.broadcast("state", self.snapshot_state())
        return self.snapshot_state()

    def apply_workflow_preset(self, preset_id: str) -> dict[str, Any]:
        pid = str(preset_id or "").strip()
        if pid not in ("classic_3", "lifecycle_5"):
            raise ValueError("Unsupported workflow preset (expected 'classic_3' or 'lifecycle_5')")
        with self._lock:
            if self.workflow_preset != pid:
                self.workflow_preset = pid
                self.stages = _lifecycle_stages() if pid == "lifecycle_5" else _default_stages()
                self.active_stage = next(iter(self.stages.keys()))
                self._save_persisted()
        self.add_log("STAGE", f"已切换工作流模板 -> {'全生命周期 5 阶段' if pid == 'lifecycle_5' else '经典 3 阶段'}")
        snap = self.snapshot_state()
        self.broadcast("state", snap)
        return snap

    def register_turnaround(
        self,
        *,
        stage_id: str | None = None,
        image_path: str = "",
        image_data_url: str = "",
        breakdown_path: str = "",
        part_names: list[str] | None = None,
        brief: str = "",
        pose_preset: str = "apose_40",
        prompt_used: str = "",
        source_kind: str = "upload",
    ) -> dict[str, Any]:
        sid = self.resolve_stage_id(stage_id)
        bundle = ingest_turnaround_sheet(
            self.workspace_dir,
            src_path=Path(image_path) if str(image_path or "").strip() else None,
            image_data_url=str(image_data_url or ""),
            breakdown_path=Path(breakdown_path) if str(breakdown_path or "").strip() else None,
            part_names=part_names,
            brief=brief,
            pose_preset=pose_preset,
            prompt_used=prompt_used,
            source_kind=source_kind,
        )
        pref = bundle["preflight"]
        checks = pref.get("checks") or []
        with self._lock:
            st = self.stages[sid]
            st["turnaround_bundle"] = bundle
            st["status"] = "review"
            st["status_text"] = "三视图待审" if bundle["ready_for_3d"] else "三视图需修正"
            st["metrics"] = [
                {
                    "label": c["label"],
                    "val": c["val"],
                    "ref": c["ref"],
                    "ok": bool(c["ok"]),
                }
                for c in checks[:4]
            ]
            if st.get("gate_checks"):
                st["gate_checks"][0]["ok"] = bool(bundle["ready_for_3d"])
            snap_id = f"TRN-{len(st['snapshots']) + 1:02d}"
            st["snapshots"].append(
                {
                    "id": snap_id,
                    "label": f"Turnaround ({len(bundle['views'])} views)",
                    "time": time.strftime("%H:%M:%S"),
                    "kind": "turnaround_2d",
                    "run_id": bundle["run_id"],
                }
            )
            job_id = f"TRN-{uuid.uuid4().hex[:6].upper()}"
            self.jobs[job_id] = {
                "id": job_id,
                "kind": "turnaround_slice",
                "category": "turnaround_2d",
                "provider": source_kind,
                "source": "mcp" if source_kind == "mcp_agent" else "ui",
                "stage_id": sid,
                "status": "completed",
                "started_at": now_iso(),
                "finished_at": now_iso(),
                "progress": {
                    "phase": "ready" if bundle["ready_for_3d"] else "needs_review",
                    "percent": 100,
                    "detail": f"{len(bundle['views'])} views sliced · drift {pref['top_align_drift_px']}px",
                },
                "result": {"run_id": bundle["run_id"], "ready_for_3d": bundle["ready_for_3d"]},
            }
            self._save_persisted()
            self._save_persisted_jobs()
        self.add_log(
            "2D-VIEW",
            f"[{sid.upper()}] 三视图切片与体检完成：{len(bundle['views'])} 视图，白底 {round(pref['white_bg_ratio'] * 100, 1)}%，对齐偏差 {max(pref['top_align_drift_px'], pref['bottom_align_drift_px'])}px",
        )
        self.broadcast("turnaround_ready", {"stage_id": sid, "bundle": bundle})
        self.broadcast("state", self.snapshot_state())
        return {"stage_id": sid, "bundle": bundle, "snapshot_id": snap_id}

    def start_turnaround_generation(
        self,
        *,
        stage_id: str | None = None,
        brief: str = "",
        pose_preset: str = "apose_40",
        style_notes: str = "",
        glossary_terms: list[str] | None = None,
        part_names: list[str] | None = None,
        channel: str = "agent",
        mode: str = "dry_run",
        base_url: str = "",
        model: str = "gpt-image-1",
        size: str = "1536x1024",
        api_key_env: str = "HELLO_3DNEKO_IMAGE_API_KEY",
    ) -> dict[str, Any]:
        sid = self.resolve_stage_id(stage_id)
        composed = build_turnaround_prompt(
            brief=brief,
            pose_preset=pose_preset,
            style_notes=style_notes,
            glossary_terms=glossary_terms,
            part_names=part_names,
        )
        ch = str(channel or "agent").strip().lower()
        if ch == "agent":
            instruction = (
                f"{composed['prompt']}\n\n"
                "Save the final orthogonal 3-view turnaround PNG and register it back into Studio via "
                f"MCP tool `studio_register_turnaround(stage_id='{sid}', image_path='<output.png>')`."
            )
            dispatched = self.dispatch_to_agent(stage_id=sid, instruction=instruction, mode=mode)
            return {"channel": "agent", "composed": composed, "dispatch": dispatched}

        if ch == "openai_compat":
            is_dry = str(mode).strip().lower() != "live"
            res = generate_turnaround_openai_compat(
                workspace_dir=self.workspace_dir,
                prompt=composed["prompt"],
                breaker=self.breaker,
                base_url=base_url,
                model=model,
                size=size,
                api_key_env=api_key_env,
                dry_run=is_dry,
            )
            if is_dry:
                self.add_log("2D-PLAN", f"[{sid.upper()}] 三视图 BYOK 图像接口预演就绪 ({res['endpoint']})")
                self.broadcast("state", self.snapshot_state())
                return {"channel": "openai_compat", "composed": composed, "plan": res}
            reg = self.register_turnaround(
                stage_id=sid,
                image_path=res["source_path"],
                brief=brief,
                pose_preset=pose_preset,
                prompt_used=composed["prompt"],
                source_kind="openai_compat_api",
            )
            return {"channel": "openai_compat", "composed": composed, **reg}

        raise ValueError(f"Unsupported turnaround channel: {channel}")

    def select_agent(self, agent_id: str) -> dict[str, Any]:
        with self._lock:
            ag = self.get_agent(agent_id)
            if ag is None:
                raise KeyError(f"Unknown agent: {agent_id}")
            self.active_agent = agent_id
            self._save_persisted()
        self.add_log("AGENT", f"已切换当前链接 Agent -> {ag['name']} ({ag['protocol']})")
        self.broadcast("state", self.snapshot_state())
        return ag

    def upsert_custom_agent(self, body: dict[str, Any]) -> dict[str, Any]:
        name = str(body.get("name", "")).strip()
        kind = str(body.get("kind", "cli")).strip()
        command = str(body.get("command", "")).strip()
        endpoint = str(body.get("endpoint", "")).strip()
        desc = str(body.get("desc", "")).strip() or "用户自定义 Agent 通道"
        if not name:
            raise ValueError("Agent name is required")
        if kind not in ("cli", "mcp", "manual"):
            raise ValueError("Agent kind must be cli, mcp, or manual")
        if kind == "cli" and not command:
            raise ValueError("CLI command is required for kind=cli")

        slug = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "custom"
        agent_id = str(body.get("id", "")).strip() or f"custom_{slug}_{uuid.uuid4().hex[:4]}"
        record = {
            "id": agent_id,
            "name": name,
            "kind": kind,
            "protocol": {"cli": "自定义 CLI", "mcp": "自定义 MCP", "manual": "手动接力"}[kind],
            "command": command,
            "endpoint": endpoint or (f"CLI: {command.split()[0]}" if command else "manual"),
            "desc": desc,
            "resolved_label": command.split()[0] if command else kind,
        }
        with self._lock:
            self.custom_agents = [a for a in self.custom_agents if a["id"] != agent_id]
            self.custom_agents.append(record)
            self.active_agent = agent_id
            self._save_persisted()
        self.add_log("AGENT", f"已保存并切换至自定义 Agent: {name} ({record['protocol']})")
        self.broadcast("state", self.snapshot_state())
        return record

    def delete_custom_agent(self, agent_id: str) -> bool:
        with self._lock:
            before = len(self.custom_agents)
            self.custom_agents = [a for a in self.custom_agents if a["id"] != agent_id]
            removed = len(self.custom_agents) < before
            if removed and self.active_agent == agent_id:
                self.active_agent = "mcp_bridge"
            self._save_persisted()
        if removed:
            self.add_log("AGENT", f"已移除自定义 Agent: {agent_id}")
            self.broadcast("state", self.snapshot_state())
        return removed

    def _resolve_stage_locked(self, stage_id: str | None = None) -> str:
        sid = str(stage_id).strip() if stage_id is not None and str(stage_id).strip() else self.active_stage
        if sid not in self.stages:
            raise KeyError(f"Unknown stage: {sid}")
        return sid

    def resolve_stage_id(self, stage_id: str | None = None) -> str:
        with self._lock:
            return self._resolve_stage_locked(stage_id)

    def list_tickets(self, stage_id: str | None = None, *, status: str = "all") -> dict[str, Any]:
        if not isinstance(status, str):
            raise ValueError("Parameter 'status' must be a string")
        status_clean = status.strip() or "all"
        allowed = ("all", *TICKET_STATUSES)
        if status_clean not in allowed:
            raise ValueError(f"Invalid ticket status '{status_clean}'. Expected one of: {', '.join(allowed)}")
        with self._lock:
            sid = self._resolve_stage_locked(stage_id)
            raw_tickets = self.stages[sid].get("tickets", [])
            if status_clean == "all":
                filtered = [copy.deepcopy(tk) for tk in raw_tickets]
            else:
                filtered = [copy.deepcopy(tk) for tk in raw_tickets if (tk.get("status") or "open") == status_clean]
            mcp_queue = copy.deepcopy(self.mcp_queue)
        return {
            "stage_id": sid,
            "tickets": filtered,
            "mcp_queue": mcp_queue,
        }

    def add_ticket(self, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ValueError("Ticket payload must be an object")
        status = str(body.get("status") or "open").strip()
        if status not in TICKET_STATUSES:
            raise ValueError(f"Invalid ticket status '{status}'. Expected one of: {', '.join(TICKET_STATUSES)}")
        resolution = str(body.get("resolution") or "").strip()
        author = str(body.get("author") or "user").strip() or "user"
        with self._lock:
            stage_id = self._resolve_stage_locked(body.get("stage_id"))
            stage = self.stages[stage_id]
            note = str(body.get("note", "")).strip()
            if not note:
                raise ValueError("Ticket note cannot be empty")
            ts = now_iso()
            part = str(body.get("part") if body.get("part") is not None else "Outer_Robe").strip() or "Outer_Robe"
            default_pose = stage.get("default_pose", "rest")
            pose = str(body.get("pose") if body.get("pose") is not None else default_pose).strip() or default_pose
            yaw = 0 if body.get("yaw") is None else int(body["yaw"])
            pitch = 10 if body.get("pitch") is None else int(body["pitch"])
            x_val = max(2, min(98, 50 if body.get("x") is None else int(body["x"])))
            y_val = max(2, min(98, 50 if body.get("y") is None else int(body["y"])))
            if "checked" in body and body["checked"] is not None:
                checked = bool(body["checked"])
            else:
                checked = status not in ("resolved", "wont_fix")
            ticket = {
                "id": f"{stage['short']}-{len(stage['tickets']) + 1}-{uuid.uuid4().hex[:3]}",
                "part": part,
                "pose": pose,
                "yaw": yaw,
                "pitch": pitch,
                "x": x_val,
                "y": y_val,
                "note": note,
                "checked": checked,
                "status": status,
                "resolution": resolution,
                "author": author,
                "created_at": ts,
                "updated_at": ts,
            }
            stage["tickets"].append(ticket)
            self._save_persisted()
            ticket_copy = dict(ticket)
        self.add_log("PIN", f"新建视觉工单 {ticket_copy['id']} ({ticket_copy['part']} @ {ticket_copy['pose']}): {note}")
        self.broadcast("state", self.snapshot_state())
        return ticket_copy

    def find_ticket_stage(self, ticket_id: str) -> str:
        tid = str(ticket_id or "").strip()
        if not tid:
            raise KeyError("Ticket not found: ")
        with self._lock:
            matches = [
                sid
                for sid, stage in self.stages.items()
                if any(t.get("id") == tid for t in stage.get("tickets", []))
            ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(
                f"Ambiguous ticket_id '{tid}' found in multiple stages ({', '.join(matches)}); specify stage_id"
            )
        raise KeyError(f"Ticket not found: {tid}")

    def update_ticket(self, stage_id: str | None, ticket_id: str, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ValueError("Ticket update payload must be an object")
        tid = str(ticket_id or "").strip()
        if not tid:
            raise KeyError("Ticket not found: ")

        new_status: str | None = None
        if "status" in body and body["status"] is not None:
            new_status = str(body["status"]).strip()
            if new_status not in TICKET_STATUSES:
                raise ValueError(
                    f"Invalid ticket status '{new_status}'. Expected one of: {', '.join(TICKET_STATUSES)}"
                )

        explicit_checked = "checked" in body and body["checked"] is not None
        new_checked = bool(body["checked"]) if explicit_checked else None

        has_resolution = "resolution" in body and body["resolution"] is not None
        new_resolution = str(body["resolution"]).strip() if has_resolution else None

        has_note = "note" in body and body["note"] is not None
        new_note = str(body["note"]).strip() if has_note else None
        if has_note and not new_note:
            raise ValueError("Ticket note cannot be empty")

        updated_ticket: dict[str, Any] | None = None
        changes: list[str] = []
        with self._lock:
            sid = (
                self._resolve_stage_locked(stage_id)
                if stage_id is not None and str(stage_id).strip()
                else self.find_ticket_stage(tid)
            )
            stage = self.stages[sid]
            for t in stage["tickets"]:
                if t.get("id") == tid:
                    if new_status is not None:
                        t["status"] = new_status
                        changes.append(f"status={new_status}")
                    if explicit_checked:
                        t["checked"] = bool(new_checked)
                        changes.append(f"checked={t['checked']}")
                    elif new_status in ("resolved", "wont_fix"):
                        t["checked"] = False
                        changes.append("checked=False")
                    elif new_status == "open":
                        t["checked"] = True
                        changes.append("checked=True")
                    if has_resolution and new_resolution is not None:
                        t["resolution"] = new_resolution
                        if new_resolution:
                            changes.append(f"resolution={new_resolution[:80]}")
                    if has_note and new_note:
                        t["note"] = new_note
                        changes.append("note updated")
                    t.setdefault("status", "open")
                    t.setdefault("resolution", "")
                    t.setdefault("author", "user")
                    t["updated_at"] = now_iso()
                    self._save_persisted()
                    updated_ticket = dict(t)
                    break

        if updated_ticket is None:
            raise KeyError(f"Ticket not found: {tid}")
        if changes:
            self.add_log("PIN", f"更新工单 {tid} ({sid}): {', '.join(changes)}")
        self.broadcast("state", self.snapshot_state())
        return updated_ticket

    def switch_asset(
        self,
        stage_id: str | None = None,
        asset_path: str | None = None,
        snapshot_id: str | None = None,
        *,
        activate: bool = True,
    ) -> dict[str, Any]:
        resolved_asset: Path | None = None
        if asset_path is not None and str(asset_path).strip():
            resolved_asset = _validate_asset_path(str(asset_path))
        snap_id = str(snapshot_id).strip() if snapshot_id is not None and str(snapshot_id).strip() else None

        with self._lock:
            sid = self._resolve_stage_locked(stage_id)
            stage = self.stages[sid]
            matched_snap: dict[str, Any] | None = None
            if snap_id is not None:
                for sn in stage.get("snapshots", []):
                    if sn.get("id") == snap_id:
                        matched_snap = sn
                        break
                if matched_snap is None:
                    raise KeyError(f"Snapshot not found: {snap_id}")

            if resolved_asset is not None:
                stage["asset_path"] = str(resolved_asset)
            if matched_snap is not None:
                for sn in stage.get("snapshots", []):
                    sn["active"] = sn.get("id") == snap_id
                if resolved_asset is None:
                    snap_asset = str(matched_snap.get("asset_path") or "").strip()
                    if snap_asset:
                        stage["asset_path"] = snap_asset
            if activate:
                self.active_stage = sid

            active_snap = next((dict(sn) for sn in stage.get("snapshots", []) if sn.get("active")), None)
            self._save_persisted()
            result = {
                "active_stage": self.active_stage,
                "stage_id": sid,
                "asset_path": stage["asset_path"],
                "active_snapshot": active_snap,
            }

        details: list[str] = [f"stage={sid}"]
        if resolved_asset is not None:
            details.append(f"asset={resolved_asset.name}")
        if snap_id is not None:
            details.append(f"snapshot={snap_id}")
        if activate:
            details.append("activated")
        self.add_log("ASSET", f"切换工作区资产（{', '.join(details)}）")
        self.broadcast("state", self.snapshot_state())
        return result

    def submit_candidate(
        self,
        stage_id: str | None,
        candidate_name: str,
        summary: str = "",
        *,
        asset_path: str | None = None,
    ) -> dict[str, Any]:
        cname = str(candidate_name or "").strip()
        if not cname:
            raise ValueError("Candidate name is required")
        resolved_asset: Path | None = None
        if asset_path is not None and str(asset_path).strip():
            resolved_asset = _validate_asset_path(str(asset_path))
        meta = str(summary or "").strip() or "MCP Agent 提交的新候选模型"

        with self._lock:
            sid = self._resolve_stage_locked(stage_id)
            st = self.stages[sid]
            for sn in st["snapshots"]:
                sn["active"] = False
            snap: dict[str, Any] = {
                "id": f"mcp_{uuid.uuid4().hex[:5]}",
                "name": cname,
                "meta": meta,
                "created_at": now_iso(),
                "active": True,
            }
            if resolved_asset is not None:
                snap["asset_path"] = str(resolved_asset)
                st["asset_path"] = str(resolved_asset)
            elif st.get("asset_path"):
                snap["asset_path"] = str(st["asset_path"])
            st["snapshots"].insert(0, snap)
            st["status"] = "pending"
            st["status_text"] = "待人工签收"
            self._save_persisted()
            snap_copy = dict(snap)
            stage_asset_path = st["asset_path"]

        self.add_log("MCP-SUBMIT", f"外部 Agent 提交新候选：{cname} — {meta}")
        self.broadcast("state", self.snapshot_state())
        return {
            "ok": True,
            "stage_id": sid,
            "candidate": cname,
            "snapshot": snap_copy,
            "asset_path": stage_asset_path,
        }

    def delete_ticket(self, stage_id: str, ticket_id: str) -> bool:
        with self._lock:
            stage = self.stages[stage_id]
            before = len(stage["tickets"])
            stage["tickets"] = [t for t in stage["tickets"] if t["id"] != ticket_id]
            removed = len(stage["tickets"]) < before
            if removed:
                self._save_persisted()
        if removed:
            self.add_log("PIN", f"已删除工单 {ticket_id}")
            self.broadcast("state", self.snapshot_state())
        return removed

    def update_gate(self, stage_id: str, decision: str, check_index: int | None = None, check_val: bool | None = None) -> dict[str, Any]:
        with self._lock:
            stage = self.stages[stage_id]
            if check_index is not None and 0 <= check_index < len(stage["gate_checks"]):
                stage["gate_checks"][check_index]["ok"] = bool(check_val)
            elif decision == "approve":
                stage["status"] = "passed"
                stage["status_text"] = "已签收"
                for g in stage["gate_checks"]:
                    g["ok"] = True
                self.add_log("GATE", f"人工审核门已签收 {_stage_log_label(stage)}")
            elif decision == "reject":
                stage["status"] = "blocked"
                stage["status_text"] = "打回重修"
                self.add_log("GATE", f"人工审核门已打回 {_stage_log_label(stage)}，等待补充工单再派发")
            elif decision == "rollback":
                if len(stage["snapshots"]) > 1:
                    for idx, sn in enumerate(stage["snapshots"]):
                        sn["active"] = idx == len(stage["snapshots"]) - 1
                self.add_log("ROLLBACK", f"已切换 {_stage_log_label(stage)} 回滚快照指针")
            self._save_persisted()
        self.broadcast("state", self.snapshot_state())
        return stage

    def pull_dispatch(
        self,
        stage_id: str | None = None,
        job_id: str | None = None,
        *,
        ack: bool = False,
    ) -> dict[str, Any]:
        raw_sid = str(stage_id).strip() if stage_id is not None and str(stage_id).strip() else None
        jid = str(job_id).strip() if job_id is not None and str(job_id).strip() else None

        with self._lock:
            sid = self._resolve_stage_locked(raw_sid) if raw_sid is not None else None

            matched: list[dict[str, Any]] = []
            kept: list[dict[str, Any]] = []
            for item in self.mcp_queue:
                item_jid = item.get("job_id")
                item_stage = (item.get("payload") or {}).get("stage_id") or item.get("stage_id")
                is_match = True
                if jid is not None and item_jid != jid:
                    is_match = False
                if sid is not None and item_stage != sid:
                    is_match = False
                if is_match:
                    matched.append(copy.deepcopy(item))
                else:
                    kept.append(item)

            claimed_ids: list[str] = []
            if ack and matched:
                self.mcp_queue = kept
                claimed_at = now_iso()
                for item in matched:
                    item_jid = item.get("job_id")
                    if item_jid and item_jid in self.jobs:
                        target_job = self.jobs[item_jid]
                        if target_job.get("status") == "waiting_mcp_consumer":
                            target_job["status"] = "claimed"
                            if isinstance(target_job.get("progress"), dict):
                                target_job["progress"]["phase"] = "claimed"
                        target_job["claimed_at"] = claimed_at
                        claimed_ids.append(str(item_jid))
            remaining = len(self.mcp_queue)

        if ack and matched:
            self.add_log(
                "MCP",
                f"外部 Agent 已认领 {len(matched)} 条 MCP 派单（jobs={', '.join(claimed_ids) or '-'}，剩余队列={remaining}）",
            )
            self.broadcast("state", self.snapshot_state())

        return {
            "acked": bool(ack),
            "count": len(matched),
            "remaining": remaining,
            "items": matched,
        }

    def list_skill_nodes(self) -> list[dict[str, Any]]:
        return list_skill_nodes()

    def read_skill_node(self, skill_id: str, *, max_chars: int = 18000) -> dict[str, Any]:
        doc_bundle = read_skill_document(skill_id, max_chars=max_chars)
        with self._lock:
            st = self.stages.get(self.active_stage) or next(iter(self.stages.values()))
            asset_path = str(st.get("asset_path") or "").strip()
        preview = build_skill_repair_instruction(
            skill_id,
            asset_path=asset_path,
            out_dir=f"outputs/{skill_id}",
            inline_excerpt_chars=1600,
        )
        return {
            **doc_bundle,
            "cli_example": preview["cli_example"],
            "skill_files": preview["skill_files"],
            "repair_prompt_preview": preview["instruction"],
        }

    def dispatch_skill_repair(
        self,
        skill_id: str,
        *,
        stage_id: str | None = None,
        agent_id: str | None = None,
        asset_path: str = "",
        instruction: str = "",
        mode: str = "dry_run",
    ) -> dict[str, Any]:
        with self._lock:
            target_stage = stage_id or self.active_stage
            if target_stage not in self.stages:
                raise StageEditError("stageNotFound")
            st = self.stages[target_stage]
            resolved_asset = str(asset_path or "").strip() or str(st.get("asset_path") or "").strip()

        pack = build_skill_repair_instruction(
            skill_id,
            asset_path=resolved_asset,
            out_dir=f"outputs/{skill_id}",
            custom_note=instruction,
        )
        res = self.dispatch_to_agent(
            stage_id=target_stage,
            agent_id=agent_id,
            instruction=pack["instruction"],
            mode=mode,
        )
        skill_info = pack["skill"]
        self.add_log(
            "SKILL",
            f"已触发能力节点 [{skill_info['code']}] {skill_info['name_zh']} ({mode})，已强制挂载 Skill：{', '.join(pack['skill_files'])}",
        )
        return {
            **res,
            "skill": skill_info,
            "skill_files": pack["skill_files"],
            "cli_example": pack["cli_example"],
        }

    # --- Real BYOA Agent Dispatcher ---
    def build_task_pack(self, stage_id: str, instruction: str = "") -> tuple[str, dict[str, Any]]:
        with self._lock:
            st = self.stages[stage_id]
            ag = self.get_agent(self.active_agent) or self.list_agents()[0]
            selected_tickets = [t for t in st["tickets"] if t.get("checked", True)]
            latest_render = st.get("latest_render")
            stage_title = str(st.get("title") or st.get("short") or stage_id)
            stage_note = str(st.get("note") or "")
        payload = {
            "schema": "hello-3dneko-studio/v1",
            "stage_id": stage_id,
            "stage_title": stage_title,
            "agent_id": ag["id"],
            "agent_name": ag["name"],
            "selected_model": self.active_models.get(ag["id"], "") or "default",
            "reasoning_effort": self.active_efforts.get(ag["id"], "") or "auto",
            "asset_path": st.get("asset_path") or "(procedural demo)",
            "blender": self.blender_info,
            "latest_render_summary": latest_render.get("summary") if isinstance(latest_render, dict) else None,
            "visual_tickets": selected_tickets,
            "instruction": instruction.strip(),
            "created_at": now_iso(),
        }
        if stage_note:
            payload["stage_note"] = stage_note
        lines = [
            "[Hello 3DNeko Studio · Agent Task Pack]",
            f"Stage: {stage_title}",
            f"Asset: {payload['asset_path']}",
            f"Headless Blender: {self.blender_info.get('version')} ({self.blender_info.get('cycles_device')})",
            "",
            f"Visual Pin Tickets ({len(selected_tickets)}):",
        ]
        if stage_note:
            lines.insert(2, f"Stage note: {stage_note}")
        if not selected_tickets:
            lines.append("- Follow the stage acceptance gates and report back via Studio MCP or rendered previews.")
        else:
            for idx, tk in enumerate(selected_tickets, 1):
                lines.append(
                    f"{idx}. [{tk['id']}] part={tk['part']} pose={tk['pose']} orbit=({tk['yaw']}deg,{tk['pitch']}deg) xy=({tk['x']}%,{tk['y']}%): {tk['note']}"
                )
        if instruction.strip():
            lines.extend(["", "Additional Instruction:", instruction.strip()])
        return "\n".join(lines), payload

    def dispatch_to_agent(
        self,
        stage_id: str,
        agent_id: str | None = None,
        instruction: str = "",
        mode: str = "dry_run",
    ) -> dict[str, Any]:
        with self._lock:
            if stage_id not in self.stages:
                raise StageEditError("stageNotFound")
            ag = self.select_agent(agent_id) if agent_id else self.get_agent(self.active_agent)
            if ag is None:
                raise KeyError(f"Agent not found: {self.active_agent}")

            prompt_text, payload = self.build_task_pack(stage_id, instruction=instruction)
            job_id = f"agent_{ag['id']}_{uuid.uuid4().hex[:6]}"
            job: dict[str, Any] = {
                "id": job_id,
                "kind": f"agent_{ag['kind']}",
                "agent_id": ag["id"],
                "agent_name": ag["name"],
                "stage_id": stage_id,
                "mode": mode,
                "status": "queued",
                "input_path": str(payload.get("asset_path") or ""),
                "work_dir": str(self.workspace_dir),
                "started_at": now_iso(),
                "finished_at": None,
                "progress": {"phase": "queued"},
                "result": None,
                "error": None,
                "log_tail": [],
            }
            self.jobs[job_id] = job

            if ag["kind"] == "mcp":
                self.mcp_queue.append({"job_id": job_id, "prompt": prompt_text, "payload": payload})
                job["status"] = "waiting_mcp_consumer"
                job["progress"]["phase"] = "waiting_mcp_consumer"
                job_copy = self._sanitize_job(job)

        if ag["kind"] == "mcp":
            self.add_log(
                "MCP",
                f"[{job_id}] 已将 {len(payload['visual_tickets'])} 条视觉工单推入 MCP 队列，等待外部 Agent 调用 studio_list_tickets / studio_pull_dispatch",
            )
            self.broadcast("state", self.snapshot_state())
            return {"job": job_copy, "prompt": prompt_text, "payload": payload}

        if ag["kind"] == "manual":
            with self._lock:
                job["status"] = "ready_for_copy"
                job["progress"]["phase"] = "ready_for_copy"
                job["finished_at"] = now_iso()
                job_copy = self._sanitize_job(job)
            self.add_log("PACK", f"[{job_id}] 已生成零密钥任务接力包（{len(payload['visual_tickets'])} 条工单）")
            self.broadcast("state", self.snapshot_state())
            return {"job": job_copy, "prompt": prompt_text, "payload": payload}

        # CLI Agent execution
        try:
            raw_cmd = str(ag.get("command", "")).strip()
            tokens = _split_cli(raw_cmd)
            if not tokens:
                raise ValueError("Agent CLI command is empty")

            exe = shutil.which(tokens[0]) or (tokens[0] if Path(tokens[0]).is_file() else "")
            uses_placeholder = any("{prompt}" in tok for tok in tokens[1:])
            argv = (
                self._inject_model_flag(ag["id"], [exe] + [tok.replace("{prompt}", prompt_text) for tok in tokens[1:]])
                if exe
                else []
            )
        except Exception as exc:
            self._fail_stage_job(job, str(exc))
            raise

        if not exe:
            msg = f"未在本机 PATH 中找到命令 `{tokens[0]}`，请先安装或切换到其他 Agent"
            with self._lock:
                job["status"] = "unavailable"
                job["progress"]["phase"] = "unavailable"
                job["error"] = msg
                job["finished_at"] = now_iso()
                job_copy = self._sanitize_job(job)
            self.add_log("WARN", msg)
            self.broadcast("state", self.snapshot_state())
            return {"job": job_copy, "error": msg, "prompt": prompt_text, "payload": payload}

        if mode != "live":
            with self._lock:
                job["status"] = "dry_run_ok"
                job["progress"]["phase"] = "dry_run_ok"
                job["finished_at"] = now_iso()
                job_copy = self._sanitize_job(job)
            self.add_log(
                "DRYRUN",
                f"[{job_id}] 通道校验通过：{ag['name']} ({_sanitize_exe_label(exe)}) 已就绪；切换「实机执行」即可真正拉起流式运行",
            )
            self.broadcast("state", self.snapshot_state())
            return {"job": job_copy, "prompt": prompt_text, "payload": payload}

        # Real streaming CLI execution
        with self._lock:
            job["status"] = "running"
            job["progress"]["phase"] = "running"
            job_copy = self._sanitize_job(job)

        def _run_cli() -> None:
            self.add_log("AGENT", f"[{job_id}] 正在启动真实 Agent 子进程：{ag['name']} ({_sanitize_exe_label(exe)})...")
            self.broadcast("state", self.snapshot_state())
            proc = None
            try:
                proc = subprocess.Popen(
                    argv,
                    cwd=str(REPO_ROOT),
                    stdin=subprocess.PIPE if not uses_placeholder else subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    **_popen_session_kwargs(),
                )
                with self._lock:
                    self._active_procs[job_id] = proc
                if not uses_placeholder and proc.stdin is not None:
                    proc.stdin.write(prompt_text + "\n")
                    proc.stdin.close()
                assert proc.stdout is not None
                try:
                    for raw in proc.stdout:
                        line = raw.rstrip()
                        if line:
                            with self._lock:
                                _append_job_log_locked(job, line)
                            self.add_log(ag["name"][:10].upper(), line[:300])
                finally:
                    proc.stdout.close()
                rc = proc.wait()
                self._finish_stage_process(job_id, proc)
                with self._lock:
                    if job.get("status") != "cancelled":
                        final_st = "completed" if rc == 0 else f"exited_{rc}"
                        job["status"] = final_st
                        job["progress"]["phase"] = final_st
                        job["finished_at"] = now_iso()
                        if rc != 0:
                            job["error"] = f"Agent CLI exited with code {rc}"
                self.add_log("AGENT", f"[{job_id}] {ag['name']} 执行结束（exit={rc}）")
            except Exception as exc:
                if proc is not None:
                    self._finish_stage_process(job_id, proc)
                self._fail_stage_job(job, str(exc))
                self.add_log("ERROR", f"[{job_id}] 启动 {ag['name']} 失败: {exc}")
            self.broadcast("state", self.snapshot_state())

        try:
            threading.Thread(target=_run_cli, daemon=True).start()
        except Exception as exc:
            self._fail_stage_job(job, str(exc))
            raise
        return {"job": job_copy, "prompt": prompt_text, "payload": payload}

    def ping_agent(self, agent_id: str | None = None, message: str = "") -> dict[str, Any]:
        return _ping_agent(self, agent_id, message, split_cli=_split_cli)

    # Resolve the existing module hooks at call time for callers that patch them.
    def _resolve_blender(self) -> str:
        return require_blender(self.blender_exe)

    def _preview_worker_script(self) -> Path:
        return PREVIEW_WORKER_SCRIPT

    def _run_triage_asset(self, path: Path, out_dir: Path) -> dict[str, Any]:
        return triage_asset(path, out_dir, blender_exe=self.blender_exe)

    def _read_retopo_progress(self, work_dir: Path, max_iters: int) -> dict[str, Any]:
        return inspect_retopo_progress(work_dir, max_iters)

    _CREDENTIAL_FIELDS: dict[str, tuple[str, ...]] = {
        "hunyuan3d": ("TENCENTCLOUD_SECRET_ID", "TENCENTCLOUD_SECRET_KEY", "HUNYUAN3D_REGION", "HUNYUAN3D_ENDPOINT"),
        "tripo3d": ("TRIPO3D_API_KEY", "TRIPO3D_MODEL", "TRIPO3D_API_BASE"),
        "meshy": ("MESHY_API_KEY", "MESHY_AI_MODEL", "MESHY_API_BASE"),
        "rodin_cli": ("HELLO_3DNEKO_HYPER3D_CMD",),
        "generic_http": ("HELLO_3DNEKO_3D_SUBMIT_URL", "HELLO_3DNEKO_3D_POLL_URL", "HELLO_3DNEKO_3D_API_KEY"),
        "image_2d": ("HELLO_3DNEKO_IMAGE_API_BASE", "HELLO_3DNEKO_IMAGE_API_KEY"),
    }
    _SECRET_KEYS: frozenset[str] = frozenset(
        {
            "TENCENTCLOUD_SECRET_ID",
            "TENCENTCLOUD_SECRET_KEY",
            "TRIPO3D_API_KEY",
            "MESHY_API_KEY",
            "HELLO_3DNEKO_3D_API_KEY",
            "HELLO_3DNEKO_IMAGE_API_KEY",
        }
    )

    @staticmethod
    def _mask_secret(val: str) -> str:
        s = str(val or "").strip()
        if not s:
            return ""
        if len(s) >= 8:
            return f"••••{s[-4:]}"
        return "••••"

    def _read_secrets_dict(self) -> dict[str, str]:
        if not self.secrets_file.is_file():
            return {}
        try:
            raw = json.loads(self.secrets_file.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(raw, dict):
            return {}
        allowed = {k for fields in self._CREDENTIAL_FIELDS.values() for k in fields}
        return {str(k): str(v).strip() for k, v in raw.items() if str(k) in allowed and str(v or "").strip()}

    def _write_secrets_dict(self, data: dict[str, str]) -> None:
        tmp = self.secrets_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.secrets_file)
        if os.name != "nt":
            try:
                os.chmod(self.secrets_file, 0o600)
            except OSError:
                pass

    def _load_workspace_secrets(self) -> None:
        saved = self._read_secrets_dict()
        for k, v in saved.items():
            if v and not os.environ.get(k, "").strip():
                os.environ[k] = v
                self._vault_keys.add(k)

    def get_credentials_summary(self) -> dict[str, dict[str, dict[str, Any]]]:
        summary: dict[str, dict[str, dict[str, Any]]] = {}
        for prov, fields in self._CREDENTIAL_FIELDS.items():
            p_map: dict[str, dict[str, Any]] = {}
            for key in fields:
                val = os.environ.get(key, "").strip()
                if key in self._SECRET_KEYS:
                    p_map[key] = {"set": bool(val), "masked": self._mask_secret(val), "secret": True}
                else:
                    p_map[key] = {"set": bool(val), "value": val, "secret": False}
            summary[prov] = p_map
        return summary

    def save_provider_credentials(
        self,
        *,
        provider: str,
        values: dict[str, Any] | None = None,
        clear: bool = False,
    ) -> dict[str, Any]:
        pid = str(provider or "").strip().lower()
        if pid not in self._CREDENTIAL_FIELDS:
            raise ValueError(f"Unsupported credentials provider: {provider}")
        allowed_fields = self._CREDENTIAL_FIELDS[pid]
        with self._lock:
            saved = self._read_secrets_dict()
            if clear:
                for key in allowed_fields:
                    saved.pop(key, None)
                    os.environ.pop(key, None)
                    self._vault_keys.discard(key)
            else:
                incoming = values if isinstance(values, dict) else {}
                for key in allowed_fields:
                    if key not in incoming:
                        continue
                    raw_val = str(incoming.get(key) or "").strip()
                    if key in self._SECRET_KEYS:
                        # Keep existing secret untouched if user left password box blank while editing region/model
                        if raw_val:
                            saved[key] = raw_val
                            os.environ[key] = raw_val
                            self._vault_keys.add(key)
                    else:
                        if raw_val:
                            saved[key] = raw_val
                            os.environ[key] = raw_val
                            self._vault_keys.add(key)
                        else:
                            saved.pop(key, None)
                            if key in self._vault_keys:
                                os.environ.pop(key, None)
                                self._vault_keys.discard(key)
            self._write_secrets_dict(saved)
        self.add_log(
            "BYOK",
            f"已清除 {pid} 本机凭据配置" if clear else f"已更新 {pid} 本机凭据配置（脱敏隔离保存于工作区）",
        )
        snap = self.snapshot_state()
        self.broadcast("state", snap)
        return {
            "provider": pid,
            "cleared": clear,
            "credentials": snap["credentials_summary"],
            "providers": snap["modeling_providers"],
        }

    def _get_modeling_provider(self, provider_id: str):
        cmd = os.environ.get("HELLO_3DNEKO_HYPER3D_CMD", "").strip() or DEFAULT_HYPER3D_CMD
        return get_modeling_provider(provider_id, hyper3d_cmd=cmd)

    def list_modeling_providers(self) -> list[dict[str, Any]]:
        cmd = os.environ.get("HELLO_3DNEKO_HYPER3D_CMD", "").strip() or DEFAULT_HYPER3D_CMD
        return probe_modeling_providers(hyper3d_cmd=cmd)

    def _poll_and_finalize_modeling(
        self,
        job_id: str,
        stage_id: str,
        provider_id: str,
        external_id: str,
        req: ModelingRequest,
        *,
        poll_interval_sec: float = 2.0,
        max_polls: int = 180,
    ) -> None:
        provider = self._get_modeling_provider(provider_id)
        out_dir = self.workspace_dir / "modeling" / job_id
        try:
            for step in range(max_polls):
                with self._lock:
                    cur_job = self.jobs.get(job_id)
                    if not cur_job or cur_job.get("status") == "cancelled":
                        return
                polled = provider.poll(external_id, req)
                st = str(polled.get("status") or "running").lower()
                with self._lock:
                    job = self.jobs.get(job_id)
                    if not job or job.get("status") == "cancelled":
                        return
                    job["progress"] = {
                        "phase": str(polled.get("phase") or st),
                        "percent": int(polled.get("percent", 50)),
                        "detail": str(polled.get("detail") or f"{provider_id} {st}"),
                    }
                    self._save_persisted_jobs()
                    snap_job = self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
                self.broadcast("job", snap_job)

                if st == "completed":
                    dl = provider.download(external_id, out_dir, req)
                    primary = str(dl.get("primary_asset") or "")
                    with self._lock:
                        job = self.jobs.get(job_id)
                        if not job or job.get("status") == "cancelled":
                            return
                        job["status"] = "completed"
                        job["finished_at"] = now_iso()
                        job["output_asset"] = primary
                        job["result"] = dl
                        job["progress"] = {"phase": "completed", "percent": 100, "detail": Path(primary).name if primary else "Downloaded"}
                        if stage_id in self.stages and primary:
                            stage = self.stages[stage_id]
                            stage["asset_path"] = primary
                            stage["status"] = "review"
                            stage["status_text"] = "3D 待验"
                            stage["snapshots"].append(
                                {
                                    "id": f"GEN-{len(stage['snapshots']) + 1:02d}",
                                    "label": f"{provider_id}: {Path(primary).name}",
                                    "time": time.strftime("%H:%M:%S"),
                                    "asset_path": primary,
                                    "external_id": external_id,
                                }
                            )
                            for m in stage.get("metrics") or []:
                                if m.get("label") == "Provider":
                                    m["val"] = provider_id
                                elif m.get("label") == "External ID":
                                    m["val"] = external_id[:14]
                        self._save_persisted()
                        self._save_persisted_jobs()
                        snap_job = self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
                    self.add_log("3D-GEN", f"[{job_id}] 3D 产物下载完成并已绑定至 {stage_id.upper()}: {Path(primary).name if primary else out_dir.name}")
                    self.broadcast("job", snap_job)
                    self.broadcast("state", self.snapshot_state())
                    return

                if st == "failed":
                    err_msg = str(polled.get("detail") or "Remote modeling task failed")
                    with self._lock:
                        job = self.jobs.get(job_id)
                        if job:
                            job["status"] = "failed"
                            job["error"] = redact_secrets(err_msg)
                            job["finished_at"] = now_iso()
                            job["progress"] = {"phase": "failed", "percent": 0, "detail": redact_secrets(err_msg)}
                            self._save_persisted_jobs()
                            snap_job = self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
                    self.add_log("ERROR", f"[{job_id}] AI 3D 建模失败（零自动重试）: {redact_secrets(err_msg)}")
                    self.broadcast("job", snap_job)
                    self.broadcast("state", self.snapshot_state())
                    return

                if step + 1 < max_polls and poll_interval_sec > 0:
                    time.sleep(poll_interval_sec)

            with self._lock:
                job = self.jobs.get(job_id)
                if job and job.get("status") == "running":
                    job["status"] = "interrupted_recoverable"
                    job["error"] = "Poll window elapsed; external_id persisted for safe resume"
                    self._save_persisted_jobs()
                    snap_job = self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
            self.broadcast("job", snap_job)
            self.broadcast("state", self.snapshot_state())
        except Exception as exc:
            clean_err = redact_secrets(str(exc))
            with self._lock:
                job = self.jobs.get(job_id)
                if job and job.get("status") != "cancelled":
                    job["status"] = "interrupted_recoverable" if external_id else "failed"
                    job["error"] = clean_err
                    job["finished_at"] = now_iso()
                    self._save_persisted_jobs()
                    snap_job = self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
            self.add_log("ERROR", f"[{job_id}] AI 3D 轮询/下载中断（已保底 external_id={external_id}）: {clean_err}")
            self.broadcast("job", snap_job)
            self.broadcast("state", self.snapshot_state())

    def start_modeling_job(
        self,
        *,
        stage_id: str | None = None,
        provider: str = "rodin_cli",
        action: str = "generate",
        images: list[str] | None = None,
        prompt: str = "",
        tier: str = "Gen-2.5-High",
        mesh_mode: str = "Raw",
        source_external_id: str = "",
        submit_url: str = "",
        poll_url_template: str = "",
        api_key_env: str = "HELLO_3DNEKO_3D_API_KEY",
        dry_run: bool = True,
        sync: bool = False,
        poll_interval_sec: float = 2.0,
    ) -> dict[str, Any]:
        sid = self.resolve_stage_id(stage_id)
        img_paths = [Path(p) for p in (images or []) if str(p).strip()]
        # Convenience fallback: if no images supplied and a turnaround bundle exists in workspace stages, attach its views
        if not img_paths and action == "generate":
            with self._lock:
                candidate_bundle = self.stages[sid].get("turnaround_bundle")
                if not candidate_bundle:
                    for st_item in self.stages.values():
                        if st_item.get("turnaround_bundle"):
                            candidate_bundle = st_item["turnaround_bundle"]
                            break
            if isinstance(candidate_bundle, dict):
                img_paths = [Path(v["path"]) for v in candidate_bundle.get("views") or [] if v.get("path")]

        req = ModelingRequest(
            provider=provider,
            action=action,
            images=img_paths,
            prompt=prompt,
            tier=tier,
            mesh_mode=mesh_mode,
            source_external_id=source_external_id,
            submit_url=submit_url,
            poll_url_template=poll_url_template,
            api_key_env=api_key_env,
        )
        job_id = f"GEN-{uuid.uuid4().hex[:6].upper()}"
        if dry_run:
            plan = {
                "status": "dry_run",
                "job_id": job_id,
                "stage_id": sid,
                "provider": provider,
                "action": action,
                "tier": tier,
                "mesh_mode": mesh_mode,
                "images": [str(p) for p in img_paths],
                "prompt": prompt,
                "circuit_breaker": self.get_circuit_breaker_status(),
            }
            self.add_log("3D-PLAN", f"[{sid.upper()}] AI 3D 建模预演通过 ({provider} · {action} · {len(img_paths)} 图)")
            self.broadcast("state", self.snapshot_state())
            return plan

        self.breaker.check_before_call(f"modeling_submit:{provider}:{action}")
        prov = self._get_modeling_provider(provider)
        succeeded = False
        try:
            submitted = prov.submit(req)
            succeeded = True
        except Exception as exc:
            raise PaidCallGuardError(redact_secrets(str(exc))) from None
        finally:
            self.breaker.record_attempt(succeeded)

        external_id = str(submitted["external_id"])
        job_record = {
            "id": job_id,
            "kind": "ai_3d_generate",
            "category": "ai_3d_api",
            "provider": provider,
            "source": "ui",
            "stage_id": sid,
            "action": action,
            "external_id": external_id,
            "status": "running",
            "started_at": now_iso(),
            "progress": {"phase": str(submitted.get("status") or "queued"), "percent": 15, "detail": f"Submitted ({external_id})"},
            "request_meta": {
                "provider": provider,
                "action": action,
                "submit_url": submit_url,
                "poll_url_template": poll_url_template,
                "api_key_env": api_key_env,
            },
            "log_tail": [f"Submitted {provider} ({action}) -> external_id={external_id}"],
        }
        with self._lock:
            self.jobs[job_id] = job_record
            self._save_persisted_jobs()
            job_snap = self._sanitize_job(job_record, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
        self.add_log("3D-GEN", f"[{job_id}] 已提交 {provider} 3D 建模任务并落盘 external_id={external_id}")
        self.broadcast("job", job_snap)
        self.broadcast("state", self.snapshot_state())

        if sync:
            self._poll_and_finalize_modeling(
                job_id, sid, provider, external_id, req, poll_interval_sec=poll_interval_sec
            )
            with self._lock:
                final_job = self._sanitize_job(self.jobs[job_id], compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
            return {"job": final_job, "external_id": external_id}

        threading.Thread(
            target=self._poll_and_finalize_modeling,
            args=(job_id, sid, provider, external_id, req),
            kwargs={"poll_interval_sec": poll_interval_sec},
            daemon=True,
        ).start()
        return {"job": job_snap, "external_id": external_id}

    def resume_modeling_job(self, job_id: str, *, sync: bool = False, poll_interval_sec: float = 2.0) -> dict[str, Any]:
        """Resume polling/downloading a persisted external_id WITHOUT re-submitting a paid call."""
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError(f"Unknown job: {job_id}")
            external_id = str(job.get("external_id") or "").strip()
            if not external_id:
                raise ValueError(f"Job '{job_id}' has no persisted external_id to resume")
            if job.get("status") == "running":
                return {"job": self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT), "resumed": False}
            meta = job.get("request_meta") or {}
            provider = str(meta.get("provider") or job.get("provider") or "rodin_cli")
            stage_id = str(job.get("stage_id") or self.active_stage)
            req = ModelingRequest(
                provider=provider,
                action=str(meta.get("action") or job.get("action") or "generate"),
                submit_url=str(meta.get("submit_url") or ""),
                poll_url_template=str(meta.get("poll_url_template") or ""),
                api_key_env=str(meta.get("api_key_env") or "HELLO_3DNEKO_3D_API_KEY"),
            )
            job["status"] = "running"
            job["error"] = ""
            job["progress"] = {"phase": "resuming_poll", "percent": 30, "detail": f"Resuming poll ({external_id})"}
            self._save_persisted_jobs()
            job_snap = self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)

        self.add_log("3D-GEN", f"[{job_id}] 幂等恢复轮询（不重复扣费）external_id={external_id}")
        self.broadcast("job", job_snap)
        self.broadcast("state", self.snapshot_state())

        if sync:
            self._poll_and_finalize_modeling(
                job_id, stage_id, provider, external_id, req, poll_interval_sec=poll_interval_sec
            )
            with self._lock:
                final_job = self._sanitize_job(self.jobs[job_id], compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
            return {"job": final_job, "resumed": True}

        threading.Thread(
            target=self._poll_and_finalize_modeling,
            args=(job_id, stage_id, provider, external_id, req),
            kwargs={"poll_interval_sec": poll_interval_sec},
            daemon=True,
        ).start()
        return {"job": job_snap, "resumed": True}

    # --- Built-in MCP JSON-RPC 2.0 Handler ---
    def handle_mcp_rpc(self, body: Any) -> dict[str, Any] | None:
        is_tool_call = isinstance(body, dict) and str(body.get("method") or "").strip() == "tools/call"
        params = body.get("params") if is_tool_call and isinstance(body.get("params"), dict) else {}
        tool_name = str(params.get("name") or "").strip() if is_tool_call else ""
        tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}

        if is_tool_call and tool_name and self.mcp_dispatch_hold and tool_name not in _MCP_READ_ONLY_TOOLS:
            entry = {
                "call_id": f"MCP-{uuid.uuid4().hex[:6].upper()}",
                "ts": time.strftime("%H:%M:%S"),
                "tool_name": tool_name,
                "stage_id": str(tool_args.get("stage_id") or self.active_stage),
                "status": "blocked",
                "duration_ms": 0,
                "linked_job_id": "",
                "args_summary": _summarize_compact(tool_args, 140),
                "result_summary": "Blocked by Studio Dispatch Hold",
            }
            with self._lock:
                self.mcp_activity.insert(0, entry)
                self.mcp_activity = self.mcp_activity[:100]
            self.broadcast("mcp_activity", entry)
            return {
                "jsonrpc": "2.0",
                "id": body.get("id"),
                "error": {
                    "code": -32001,
                    "message": "MCP write/execution is paused by Studio Dispatch Hold.",
                },
            }

        t0 = time.perf_counter()
        resp = _dispatch_mcp_rpc(self, body)
        elapsed_ms = int(round((time.perf_counter() - t0) * 1000))

        if is_tool_call and tool_name:
            ok = isinstance(resp, dict) and "error" not in resp
            linked_job_id = ""
            result_summary = ""
            if ok:
                try:
                    content = resp["result"]["content"][0]["text"]
                    parsed = json.loads(content)
                    if isinstance(parsed, dict):
                        if isinstance(parsed.get("job"), dict) and parsed["job"].get("id"):
                            linked_job_id = str(parsed["job"]["id"])
                        elif parsed.get("id") and str(parsed.get("id")).startswith(("JOB-", "RET-", "TRI-", "PRV-", "GEN-", "TRN-")):
                            linked_job_id = str(parsed["id"])
                        elif parsed.get("job_id"):
                            linked_job_id = str(parsed["job_id"])
                    result_summary = _summarize_compact(parsed, 150)
                except Exception:
                    result_summary = "ok"
            elif isinstance(resp, dict) and isinstance(resp.get("error"), dict):
                result_summary = _summarize_compact(resp["error"].get("message", "error"), 150)

            if linked_job_id:
                with self._lock:
                    if linked_job_id in self.jobs:
                        self.jobs[linked_job_id]["source"] = "mcp"

            entry = {
                "call_id": f"MCP-{uuid.uuid4().hex[:6].upper()}",
                "ts": time.strftime("%H:%M:%S"),
                "tool_name": tool_name,
                "stage_id": str(tool_args.get("stage_id") or self.active_stage),
                "status": "ok" if ok else "error",
                "duration_ms": elapsed_ms,
                "linked_job_id": linked_job_id,
                "args_summary": _summarize_compact(tool_args, 140),
                "result_summary": result_summary,
            }
            with self._lock:
                self.mcp_activity.insert(0, entry)
                self.mcp_activity = self.mcp_activity[:100]
            self.broadcast("mcp_activity", entry)
        return resp


def make_handler(manager: StudioStateManager):
    return _make_handler(
        manager,
        ui_html_path=lambda: UI_HTML_PATH,
        safe_name_re=lambda: SAFE_NAME_RE,
        probe_local_models=lambda: _probe_local_models(),
    )


def create_studio_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    workspace_dir: Path | None = None,
    blender_exe: str = DEFAULT_BLENDER_EXE,
) -> tuple[ThreadingHTTPServer, StudioStateManager]:
    ws = workspace_dir or Path(tempfile.gettempdir()) / "hello_3dneko_studio"
    manager = StudioStateManager(workspace_dir=ws, blender_exe=blender_exe)
    server = ThreadingHTTPServer((host, port), make_handler(manager))
    return server, manager


def run_studio_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    workspace_dir: Path | None = None,
    blender_exe: str = DEFAULT_BLENDER_EXE,
    open_browser: bool = False,
) -> int:
    server, manager = create_studio_server(
        host=host,
        port=port,
        workspace_dir=workspace_dir,
        blender_exe=blender_exe,
    )
    url = f"http://{host}:{server.server_port}"
    print(f"Hello 3DNeko Studio running at {url}")
    print(f"Workspace: {manager.workspace_dir}")
    print(f"MCP Endpoint: {url}/mcp (or Stdio via `python run_pipeline.py studio-mcp --studio-url {url}`)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
