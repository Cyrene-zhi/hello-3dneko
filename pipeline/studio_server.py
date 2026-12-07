"""Hello 3DNeko Studio — Lightweight, zero-dependency local web workbench & MCP hub.

Features:
  1. Headless Blender bridge (strict MIT <-> GPL subprocess isolation; zero bpy import).
  2. Real BYOA (Bring Your Own Agent) engine: auto-detects installed CLIs
     (codex / claude / gemini), supports custom user-defined CLI/MCP agents,
     real subprocess streaming + cancellation, and a built-in MCP JSON-RPC 2.0 endpoint.
  3. Live Server-Sent Events (SSE) log & state sync + visual pin ticket queue +
     human-in-the-loop approval gate.
"""

from __future__ import annotations

import copy
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from pipeline.asset_triage import triage_asset
from pipeline.config import DEFAULT_BLENDER_EXE, REPO_ROOT, now_iso, require_blender
from pipeline.studio_mcp_tools import (
    DEFAULT_RETOPO_MAX_FACES,
    DEFAULT_RETOPO_MIN_FACES,
    PYMESHLAB_OPERATIONS,
    TICKET_STATUSES,
    handle_mcp_rpc as _dispatch_mcp_rpc,
    inspect_retopo_progress,
)

PREVIEW_WORKER_SCRIPT = REPO_ROOT / "blender_scripts" / "studio_preview_worker.py"
UI_HTML_PATH = Path(__file__).resolve().parent / "studio_ui.html"
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
ALLOWED_ASSET_SUFFIXES = frozenset({".glb", ".gltf", ".blend"})
ALLOWED_PYMESHLAB_OPERATIONS = frozenset(PYMESHLAB_OPERATIONS)
JOB_LOG_TAIL_LIMIT = 40
JOB_LOG_LINE_MAX_CHARS = 300
SNAPSHOT_JOB_LOG_TAIL_LIMIT = 5


def _validate_asset_path(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Asset path is required")
    cleaned = raw_path.strip()
    try:
        resolved = Path(cleaned).resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Asset file not found: {cleaned}") from exc
    if not resolved.is_file():
        raise ValueError(f"Asset path is not a file: {cleaned}")
    if resolved.suffix.lower() not in ALLOWED_ASSET_SUFFIXES:
        allowed = ", ".join(sorted(ALLOWED_ASSET_SUFFIXES))
        raise ValueError(f"Unsupported asset format '{resolved.suffix}'. Expected one of: {allowed}")
    return resolved


def _popen_session_kwargs() -> dict[str, Any]:
    return {"start_new_session": True} if os.name != "nt" else {}


def _terminate_process_tree(proc: subprocess.Popen[Any]) -> None:
    """Best-effort termination of a subprocess and any child processes (e.g. headless Blender)."""
    poll_fn = getattr(proc, "poll", None)
    if callable(poll_fn) and poll_fn() is not None:
        return
    pid = getattr(proc, "pid", None)
    if isinstance(pid, int) and pid > 0:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
    if not (callable(poll_fn) and poll_fn() is not None):
        try:
            proc.terminate()
        except OSError:
            pass


def _append_job_log_locked(job: dict[str, Any], line: str) -> None:
    tail = job.setdefault("log_tail", [])
    tail.append(line[:JOB_LOG_LINE_MAX_CHARS])
    if len(tail) > JOB_LOG_TAIL_LIMIT:
        job["log_tail"] = tail[-JOB_LOG_TAIL_LIMIT:]


def _build_retopo_cmd(
    resolved_input: Path,
    work_dir: Path,
    *,
    max_iters: int,
    min_faces: int | None,
    max_faces: int | None,
    min_quad_ratio: float | None,
    min_valence4_ratio: float | None,
    pymeshlab_operation: str | None,
    dry_run: bool,
) -> list[str]:
    cmd: list[str] = [
        sys.executable,
        str(REPO_ROOT / "run_pipeline.py"),
        "retopo",
        "--input",
        str(resolved_input),
        "--out",
        str(work_dir),
        "--max-iters",
        str(max_iters),
    ]
    if min_faces is not None:
        cmd.extend(["--min-faces", str(min_faces)])
    if max_faces is not None:
        cmd.extend(["--max-faces", str(max_faces)])
    if min_quad_ratio is not None:
        cmd.extend(["--min-quad-ratio", str(min_quad_ratio)])
    if min_valence4_ratio is not None:
        cmd.extend(["--min-valence4-ratio", str(min_valence4_ratio)])
    if pymeshlab_operation is not None:
        cmd.extend(["--pymeshlab-operation", pymeshlab_operation])
    if dry_run:
        cmd.append("--dry-run")
    return cmd


def _check_int_param(name: str, val: Any, *, min_val: int | None = None, max_val: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Parameter '{name}' must be an integer")
    if min_val is not None and val < min_val:
        raise ValueError(f"Parameter '{name}' must be >= {min_val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"Parameter '{name}' must be <= {max_val}")
    return val


def _check_ratio_param(name: str, val: Any) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Parameter '{name}' must be a number in (0.0, 1.0]")
    fval = float(val)
    if not (0.0 < fval <= 1.0):
        raise ValueError(f"Parameter '{name}' must be in (0.0, 1.0]")
    return fval


def _extract_json_from_text(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    idx = stripped.rfind("{")
    checked = 0
    while idx != -1 and checked < 256:
        checked += 1
        try:
            obj, end = decoder.raw_decode(stripped, idx)
            if isinstance(obj, dict) and not stripped[end:].strip():
                return obj
        except json.JSONDecodeError:
            pass
        idx = stripped.rfind("{", 0, idx)
    return None


def _summarize_triage_profile(
    profile: dict[str, Any],
    *,
    run_id: str,
    input_path: str,
    work_dir: Path,
) -> dict[str, Any]:
    parts = profile.get("parts") if isinstance(profile.get("parts"), list) else []
    tag_set: set[str] = set()
    routes_by_part: dict[str, str] = {}
    route_counts: dict[str, int] = {}

    for part in parts:
        if not isinstance(part, dict):
            continue
        for tag in part.get("asset_tags") or []:
            if tag:
                tag_set.add(str(tag))
        route = str(part.get("recommended_retopo_route") or "").strip()
        part_name = str(part.get("object_name") or part.get("part_id") or "").strip()
        if route:
            route_counts[route] = route_counts.get(route, 0) + 1
            if part_name:
                routes_by_part[part_name] = route

    if not tag_set and isinstance(profile.get("asset_tags"), list):
        for tag in profile["asset_tags"]:
            if tag:
                tag_set.add(str(tag))

    asset_tags = sorted(tag_set)
    unique_routes = list(route_counts.keys())
    if len(unique_routes) == 1:
        recommended_route = unique_routes[0]
    elif len(unique_routes) > 1:
        recommended_route = sorted(route_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    else:
        recommended_route = str(
            profile.get("recommended_retopo_route") or profile.get("recommended_route") or "default"
        )

    scene_summary = profile.get("scene_summary") if isinstance(profile.get("scene_summary"), dict) else {}
    return {
        "run_id": run_id,
        "schema_version": str(profile.get("schema_version") or "2.1"),
        "source_path": str(profile.get("source_path") or input_path),
        "work_dir": str(work_dir),
        "mesh_count": int(scene_summary.get("mesh_count", len(parts))),
        "total_faces_raw": int(scene_summary.get("total_faces_raw", 0)),
        "shells_welded": int(scene_summary.get("shells_welded", 0)),
        "welded_non_manifold_edges": int(scene_summary.get("welded_non_manifold_edges", 0)),
        "has_existing_uv": bool(scene_summary.get("has_existing_uv", False)),
        "asset_tags": asset_tags,
        "recommended_retopo_route": recommended_route,
        "routes_by_part": routes_by_part,
        "route_counts": route_counts,
        "available_backends": dict(profile.get("available_backends") or {}),
        "triaged_at": now_iso(),
    }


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


def _detect_cli(candidates: tuple[str, ...]) -> str:
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    return ""


def _sanitize_exe_label(path_str: str) -> str:
    if not path_str:
        return "not found"
    return Path(path_str).name


def _dedupe_models(items: list[str], limit: int = 16) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        val = str(raw or "").strip()
        if not val or val in seen:
            continue
        seen.add(val)
        out.append(val)
        if len(out) >= limit:
            break
    return out


def _probe_local_models() -> dict[str, list[str]]:
    """Safely discover locally configured CLI models without reading any secrets/tokens."""
    home = Path.home()
    probed: dict[str, list[str]] = {"codex_cli": [], "claude_cli": [], "gemini_cli": []}

    # 1. Codex CLI (~/.codex/config.toml & optional model_catalog_json)
    codex_cfg = home / ".codex" / "config.toml"
    codex_found: list[str] = []
    if os.environ.get("OPENAI_MODEL"):
        codex_found.append(os.environ["OPENAI_MODEL"])
    if codex_cfg.is_file():
        try:
            txt = codex_cfg.read_text(encoding="utf-8", errors="ignore")
            m_default = re.search(r'(?m)^\s*model\s*=\s*["\']([^"\']+)["\']', txt)
            if m_default:
                codex_found.append(m_default.group(1))
            m_cat = re.search(r'(?m)^\s*model_catalog_json\s*=\s*["\']([^"\']+)["\']', txt)
            if m_cat:
                cat_path = Path(m_cat.group(1))
                if cat_path.is_file():
                    cat_data = json.loads(cat_path.read_text(encoding="utf-8", errors="ignore"))
                    entries = cat_data.get("models", []) if isinstance(cat_data, dict) else []
                    for entry in entries:
                        if isinstance(entry, dict):
                            slug = entry.get("slug") or entry.get("id") or entry.get("name")
                            if slug:
                                codex_found.append(str(slug))
                        elif isinstance(entry, str):
                            codex_found.append(entry)
        except Exception:
            pass
    probed["codex_cli"] = _dedupe_models(codex_found, limit=12)

    # 2. Claude Code CLI (~/.claude/settings.json & env model keys only)
    claude_found: list[str] = []
    for env_k in ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL"):
        if os.environ.get(env_k):
            claude_found.append(os.environ[env_k])
    claude_cfg = home / ".claude" / "settings.json"
    if claude_cfg.is_file():
        try:
            data = json.loads(claude_cfg.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                if isinstance(data.get("model"), str):
                    claude_found.append(data["model"])
                env_map = data.get("env")
                if isinstance(env_map, dict):
                    for k, v in env_map.items():
                        if isinstance(v, str) and "MODEL" in k.upper() and not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET")):
                            claude_found.append(v)
        except Exception:
            pass
    probed["claude_cli"] = _dedupe_models(claude_found, limit=10)

    # 3. Gemini CLI (~/.gemini/settings.json & GEMINI_MODEL)
    gemini_found: list[str] = []
    if os.environ.get("GEMINI_MODEL"):
        gemini_found.append(os.environ["GEMINI_MODEL"])
    gemini_cfg = home / ".gemini" / "settings.json"
    if gemini_cfg.is_file():
        try:
            data = json.loads(gemini_cfg.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                if isinstance(data.get("model"), str):
                    gemini_found.append(data["model"])
                elif isinstance(data.get("model"), dict) and isinstance(data["model"].get("name"), str):
                    gemini_found.append(data["model"]["name"])
        except Exception:
            pass
    probed["gemini_cli"] = _dedupe_models(gemini_found, limit=10)
    return probed


def _default_stages() -> dict[str, dict[str, Any]]:
    def _blank_stage(sid: str, short: str) -> dict[str, Any]:
        return {
            "id": sid,
            "short": short,
            "label": "",
            "title": short,
            "asset_path": "",
            "status": "pending",
            "status_text": "待处理",
            "default_yaw": 24,
            "default_pitch": 12,
            "default_pose": "rest",
            "metrics": [
                {"label": "Mesh Faces", "val": "-", "ref": "Run Blender", "ok": True},
                {"label": "Quad Ratio", "val": "-", "ref": "≥ 95.0%", "ok": True},
                {"label": "Non-Manifold", "val": "-", "ref": "Target 0", "ok": True},
                {"label": "Render Engine", "val": "-", "ref": "Cycles", "ok": True},
            ],
            "snapshots": [],
            "tickets": [],
            "gate_checks": [
                {"text": "Headless Blender preview & mesh telemetry verified", "ok": False},
                {"text": "Visual inspection & geometry gates approved", "ok": False},
            ],
            "latest_render": None,
            "latest_triage": None,
        }

    return {
        "s1": _blank_stage("s1", "S1"),
        "s2": _blank_stage("s2", "S2"),
        "s3": _blank_stage("s3", "S3"),
    }


def _builtin_agents() -> list[dict[str, Any]]:
    codex_exe = _detect_cli(("codex.cmd", "codex"))
    claude_exe = _detect_cli(("claude.cmd", "claude"))
    gemini_exe = _detect_cli(("gemini.cmd", "gemini"))
    probed = _probe_local_models()

    codex_official = ["gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6-luna"]
    claude_official = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]
    gemini_official = ["gemini-4-neon", "gemini-4-carbon", "gemini-4-hydrogen", "gemini-4-argon", "gemini-3.8-flash"]

    return [
        {
            "id": "mcp_bridge",
            "name": "MCP Agent Bridge",
            "kind": "mcp",
            "builtin": True,
            "available": True,
            "protocol": "MCP JSON-RPC 2.0",
            "command": "python run_pipeline.py studio-mcp",
            "endpoint": "POST /mcp  (Stdio: run_pipeline.py studio-mcp)",
            "desc": "内置 MCP 双向桥：让 Antigravity / Claude Code / Cursor 直接拉取视觉工单、驱动无头 Blender 并提交候选",
            "resolved_label": "built-in /mcp",
            "probed_models": _dedupe_models(probed["codex_cli"][:2] + probed["claude_cli"][:2] + probed["gemini_cli"][:2], limit=6),
            "models": ["", "auto (client-managed)", "gemini-4-neon", "claude-opus-5-5", "gpt-6.2-sol"],
        },
        {
            "id": "codex_cli",
            "name": "Codex CLI",
            "kind": "cli",
            "builtin": True,
            "available": bool(codex_exe),
            "protocol": "本地 CLI 子进程",
            "command": "codex exec --skip-git-repo-check -",
            "endpoint": f"CLI: {_sanitize_exe_label(codex_exe)}" if codex_exe else "未在 PATH 检测到 codex",
            "desc": "将当前阶段视觉工单与无头 Blender 遥测通过 stdin 实时派发给本地 Codex CLI 流式执行",
            "resolved_label": _sanitize_exe_label(codex_exe),
            "probed_models": probed["codex_cli"],
            "models": [""] + _dedupe_models(probed["codex_cli"] + codex_official, limit=14),
        },
        {
            "id": "claude_cli",
            "name": "Claude Code CLI",
            "kind": "cli",
            "builtin": True,
            "available": bool(claude_exe),
            "protocol": "本地 CLI 子进程",
            "command": "claude -p {prompt}",
            "endpoint": f"CLI: {_sanitize_exe_label(claude_exe)}" if claude_exe else "未在 PATH 检测到 claude",
            "desc": "将视觉工单派发给本地 Claude Code CLI 进行几何与着色器专项排障",
            "resolved_label": _sanitize_exe_label(claude_exe),
            "probed_models": probed["claude_cli"],
            "models": [""] + _dedupe_models(probed["claude_cli"] + claude_official, limit=12),
        },
        {
            "id": "gemini_cli",
            "name": "Gemini CLI",
            "kind": "cli",
            "builtin": True,
            "available": bool(gemini_exe),
            "protocol": "本地 CLI 子进程",
            "command": "gemini -p {prompt}",
            "endpoint": f"CLI: {_sanitize_exe_label(gemini_exe)}" if gemini_exe else "未在 PATH 检测到 gemini",
            "desc": "通过本地 Gemini CLI 接收任务包并推进修模或管线编排",
            "resolved_label": _sanitize_exe_label(gemini_exe),
            "probed_models": probed["gemini_cli"],
            "models": [""] + _dedupe_models(probed["gemini_cli"] + gemini_official, limit=12),
        },
        {
            "id": "manual_pack",
            "name": "Zero-Lock Manual Pack",
            "kind": "manual",
            "builtin": True,
            "available": True,
            "protocol": "Zero-Lock Pack",
            "command": "",
            "endpoint": "Clipboard Task Pack + Hot Reload",
            "desc": "无需配置任何 CLI 或 API 密钥；一键复制脱敏工单给任意外部 AI",
            "resolved_label": "clipboard",
            "probed_models": [],
            "models": ["", "any-external-model"],
        },
    ]


class StudioStateManager:
    """Thread-safe state, headless Blender runner, BYOA dispatcher, and SSE broadcaster."""

    def __init__(self, workspace_dir: Path, blender_exe: str = DEFAULT_BLENDER_EXE) -> None:
        self.workspace_dir = workspace_dir.resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        (self.workspace_dir / "renders").mkdir(parents=True, exist_ok=True)
        self.state_file = self.workspace_dir / "studio_state.json"
        self.blender_exe = blender_exe

        self._lock = threading.RLock()
        self._sse_clients: list[queue.Queue[dict[str, Any]]] = []
        self._active_procs: dict[str, subprocess.Popen[str]] = {}

        self.stages: dict[str, dict[str, Any]] = _default_stages()
        self.active_stage: str = "s1"
        self.custom_agents: list[dict[str, Any]] = []
        self.active_agent: str = "mcp_bridge"
        self.active_models: dict[str, str] = {}
        self.active_efforts: dict[str, str] = {}
        self.lang: str = "zh"
        self.onboarding_completed: bool = False
        self.logs: list[dict[str, Any]] = []
        self.mcp_queue: list[dict[str, Any]] = []
        self.jobs: dict[str, dict[str, Any]] = {}
        self.last_handshake: dict[str, Any] | None = None
        self.blender_info: dict[str, Any] = self._initial_blender_status()

        self._load_persisted()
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
            if isinstance(raw.get("active_stage"), str) and raw["active_stage"] in self.stages:
                self.active_stage = raw["active_stage"]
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
            if isinstance(raw.get("custom_agents"), list):
                self.custom_agents = raw["custom_agents"]
            if isinstance(raw.get("stages"), dict):
                for sid, sdata in raw["stages"].items():
                    if sid in self.stages and isinstance(sdata, dict):
                        for key in (
                            "status",
                            "status_text",
                            "tickets",
                            "snapshots",
                            "gate_checks",
                            "asset_path",
                            "latest_render",
                            "latest_triage",
                        ):
                            if key in sdata:
                                self.stages[sid][key] = sdata[key]
                        raw_tickets = self.stages[sid].get("tickets")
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
                            self.stages[sid]["tickets"] = normalized_tickets
        except Exception:
            pass

    def _save_persisted(self) -> None:
        payload = {
            "updated_at": now_iso(),
            "active_stage": self.active_stage,
            "active_agent": self.active_agent,
            "active_models": self.active_models,
            "active_efforts": self.active_efforts,
            "lang": self.lang,
            "onboarding_completed": self.onboarding_completed,
            "custom_agents": self.custom_agents,
            "stages": self.stages,
        }
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_file)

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
        return cleaned

    def snapshot_state(self) -> dict[str, Any]:
        with self._lock:
            agents = self.list_agents()
            if not any(a["id"] == self.active_agent for a in agents):
                self.active_agent = "mcp_bridge"
            return {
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
                "logs": copy.deepcopy(self.logs[:60]),
                "mcp_queue_len": len(self.mcp_queue),
                "last_handshake": copy.deepcopy(self.last_handshake),
                "active_jobs": [
                    self._sanitize_job(job, compact_log_limit=SNAPSHOT_JOB_LOG_TAIL_LIMIT)
                    for job in list(self.jobs.values())[-8:]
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
    def select_stage(self, stage_id: str) -> dict[str, Any]:
        with self._lock:
            if stage_id not in self.stages:
                raise KeyError(f"Unknown stage: {stage_id}")
            self.active_stage = stage_id
            self._save_persisted()
        self.broadcast("state", self.snapshot_state())
        return self.snapshot_state()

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

    def has_job(self, job_id: str) -> bool:
        jid = str(job_id or "").strip()
        if not jid:
            return False
        with self._lock:
            return jid in self.jobs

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
                self.add_log("GATE", f"人工审核门已签收 {stage['title']}")
            elif decision == "reject":
                stage["status"] = "blocked"
                stage["status_text"] = "打回重修"
                self.add_log("GATE", f"人工审核门已打回 {stage['title']}，等待补充工单再派发")
            elif decision == "rollback":
                if len(stage["snapshots"]) > 1:
                    for idx, sn in enumerate(stage["snapshots"]):
                        sn["active"] = idx == len(stage["snapshots"]) - 1
                self.add_log("ROLLBACK", f"已切换 {stage['short']} 回滚快照指针")
            self._save_persisted()
        self.broadcast("state", self.snapshot_state())
        return stage

    # --- Headless Blender real execution (GPL-isolated child process) ---
    def run_blender_probe(self) -> dict[str, Any]:
        blender_path = require_blender(self.blender_exe)
        out_dir = self.workspace_dir / "renders" / f"probe_{uuid.uuid4().hex[:8]}"
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            blender_path,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(PREVIEW_WORKER_SCRIPT),
            "--",
            "--action",
            "probe",
            "--out",
            str(out_dir),
        ]
        self.add_log("BLENDER", f"正在探针校验无头 Blender ({_sanitize_exe_label(blender_path)})...")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        probe_json = out_dir / "probe.json"
        if proc.returncode != 0 or not probe_json.is_file():
            err_tail = (proc.stderr or proc.stdout or "Blender probe failed")[-400:]
            self.add_log("ERROR", f"无头 Blender 探针失败: {err_tail}")
            raise RuntimeError(err_tail)
        data = json.loads(probe_json.read_text(encoding="utf-8"))
        with self._lock:
            self.blender_info = {
                "available": True,
                "executable_label": _sanitize_exe_label(blender_path),
                "version": data.get("blender_version", "unknown"),
                "cycles_device": data.get("cycles_device", "CPU"),
                "compute_device_type": data.get("compute_device_type", "CPU"),
                "python_version": data.get("python_version", ""),
                "probed": True,
                "last_probe_at": now_iso(),
            }
        self.add_log(
            "BLENDER",
            f"无头 Blender 就绪：v{self.blender_info['version']} · Cycles={self.blender_info['cycles_device']}",
        )
        self.broadcast("state", self.snapshot_state())
        return self.blender_info

    def start_blender_preview(
        self,
        stage_id: str | None = None,
        input_path: str = "",
        res: int = 512,
        samples: int = 12,
        sync: bool = False,
        *,
        fallback_stage_asset: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            sid = self._resolve_stage_locked(stage_id)
            cleaned_input = str(input_path or "").strip()
            if not cleaned_input and fallback_stage_asset:
                cleaned_input = str(self.stages[sid].get("asset_path") or "").strip()
        res_i = _check_int_param("res", res, min_val=256, max_val=1024)
        samples_i = _check_int_param("samples", samples, min_val=4, max_val=64)
        resolved_input: Path | None = _validate_asset_path(cleaned_input) if cleaned_input else None

        blender_path = require_blender(self.blender_exe)
        run_id = f"render_{sid}_{uuid.uuid4().hex[:6]}"
        out_dir = self.workspace_dir / "renders" / run_id
        out_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            blender_path,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(PREVIEW_WORKER_SCRIPT),
            "--",
            "--action",
            "render-preview",
            "--out",
            str(out_dir),
            "--res",
            str(res_i),
            "--samples",
            str(samples_i),
        ]
        if resolved_input is not None:
            cmd.extend(["--input", str(resolved_input)])

        job: dict[str, Any] = {
            "id": run_id,
            "kind": "blender_preview",
            "stage_id": sid,
            "status": "running",
            "input_path": str(resolved_input) if resolved_input is not None else "",
            "work_dir": str(out_dir),
            "started_at": now_iso(),
            "finished_at": None,
            "progress": {"phase": "running", "res": res_i, "samples": samples_i},
            "result": None,
            "error": None,
            "log_tail": [],
        }

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **_popen_session_kwargs(),
            )
        except Exception as exc:
            job["status"] = "failed"
            job["finished_at"] = now_iso()
            job["progress"] = {"phase": "failed", "res": res_i, "samples": samples_i}
            job["error"] = str(exc)[:600]
            with self._lock:
                self.jobs[run_id] = job
            self.add_log("ERROR", f"[{run_id}] 启动无头 Blender 渲染进程失败: {exc}")
            self.broadcast("state", self.snapshot_state())
            raise

        with self._lock:
            self.jobs[run_id] = job
            self._active_procs[run_id] = proc
            if resolved_input is not None and sid in self.stages:
                self.stages[sid]["asset_path"] = str(resolved_input)
            initial_job_copy = self._sanitize_job(job)

        source_label = resolved_input.name if resolved_input is not None else "内置开源 Demo 3D 网格"
        self.add_log("BLENDER", f"[{run_id}] 启动无头 Blender 渲染 ({source_label}, {res_i}px, {samples_i} spp)...")
        self.broadcast("state", self.snapshot_state())

        def _worker() -> dict[str, Any]:
            assert proc.stdout is not None
            try:
                for raw in proc.stdout:
                    line = raw.strip()
                    if not line:
                        continue
                    with self._lock:
                        _append_job_log_locked(job, line)
                    if any(tok in line for tok in ("Saved:", "Error", "Traceback", "Cycles", "Blender ")):
                        self.add_log("BLENDER", line[:240])
            finally:
                proc.stdout.close()

            rc = proc.wait()
            with self._lock:
                self._active_procs.pop(run_id, None)
                was_cancelled = job.get("status") == "cancelled"

            if was_cancelled:
                with self._lock:
                    if not job.get("finished_at"):
                        job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "cancelled", "res": res_i, "samples": samples_i}
                    cancelled_copy = self._sanitize_job(job)
                self.broadcast("state", self.snapshot_state())
                return cancelled_copy

            report_file = out_dir / "preview_report.json"
            if rc == 0 and report_file.is_file():
                report = json.loads(report_file.read_text(encoding="utf-8"))
                urls = {
                    k: f"/api/renders/{run_id}/{fname}"
                    for k, fname in report.get("renders", {}).items()
                }
                render_bundle = {
                    "run_id": run_id,
                    "source": report.get("source"),
                    "blender_version": report.get("blender_version"),
                    "cycles_device": report.get("cycles_device"),
                    "elapsed_seconds": report.get("elapsed_seconds"),
                    "summary": report.get("summary", {}),
                    "parts": report.get("parts", []),
                    "urls": urls,
                    "rendered_at": now_iso(),
                }
                with self._lock:
                    self.blender_info["version"] = report.get("blender_version", self.blender_info.get("version"))
                    self.blender_info["cycles_device"] = report.get("cycles_device", self.blender_info.get("cycles_device"))
                    self.blender_info["probed"] = True
                    self.blender_info["last_probe_at"] = now_iso()
                    if sid in self.stages:
                        self.stages[sid]["latest_render"] = render_bundle
                        s = report.get("summary", {})
                        self.stages[sid]["metrics"] = [
                            {"label": "无头实测面数", "val": f"{s.get('face_count', 0):,}", "ref": f"{s.get('mesh_count', 0)} 部件", "ok": True},
                            {"label": "四边面率", "val": f"{s.get('quad_pct', 0)}%", "ref": "≥ 95.0%", "ok": s.get("quad_pct", 0) >= 95.0},
                            {"label": "非流形边", "val": str(s.get("non_manifold_edges", 0)), "ref": "目标 0", "ok": s.get("non_manifold_edges", 0) == 0},
                            {"label": "Cycles 耗时", "val": f"{report.get('elapsed_seconds', 0)}s", "ref": report.get("cycles_device", "CPU"), "ok": True},
                        ]
                    job["status"] = "completed"
                    job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "completed", "res": res_i, "samples": samples_i}
                    job["result"] = render_bundle
                    job["error"] = None
                    self._save_persisted()
                self.add_log(
                    "BLENDER",
                    f"[{run_id}] 无头渲染完成（{report.get('elapsed_seconds')}s · {report.get('summary', {}).get('face_count', 0)} 面 · {report.get('cycles_device')}），3 张实拍图已回传视口",
                )
                self.broadcast("render_complete", {"stage_id": sid, "render": render_bundle})
                self.broadcast("state", self.snapshot_state())
                return render_bundle

            with self._lock:
                if job.get("status") != "cancelled":
                    job["status"] = "failed"
                    job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "failed", "res": res_i, "samples": samples_i}
                    job["error"] = f"Blender render failed with exit code {rc}"
            self.add_log("ERROR", f"[{run_id}] 无头 Blender 渲染退出码 {rc}")
            self.broadcast("state", self.snapshot_state())
            raise RuntimeError(f"Blender render failed with exit code {rc}")

        if sync:
            return _worker()
        threading.Thread(target=lambda: _safe_run(_worker), daemon=True).start()
        return initial_job_copy

    def start_triage(
        self,
        stage_id: str | None = None,
        input_path: str = "",
        *,
        sync: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            sid = self._resolve_stage_locked(stage_id)
            raw_input = str(input_path or "").strip() or str(self.stages[sid].get("asset_path") or "").strip()
        resolved_input = _validate_asset_path(raw_input)

        run_id = f"triage_{sid}_{uuid.uuid4().hex[:6]}"
        out_dir = self.workspace_dir / "triage" / run_id
        out_dir.mkdir(parents=True, exist_ok=True)

        job: dict[str, Any] = {
            "id": run_id,
            "kind": "triage",
            "stage_id": sid,
            "status": "running",
            "input_path": str(resolved_input),
            "work_dir": str(out_dir),
            "started_at": now_iso(),
            "finished_at": None,
            "progress": {"phase": "running"},
            "result": None,
            "error": None,
            "log_tail": [],
        }
        with self._lock:
            self.jobs[run_id] = job
            initial_job_copy = self._sanitize_job(job)

        def _worker() -> dict[str, Any]:
            self.add_log("TRIAGE", f"[{run_id}] 正在调用无头 Blender 对 {resolved_input.name} 执行逐件拓扑分类...")
            self.broadcast("state", self.snapshot_state())
            try:
                profile = triage_asset(resolved_input, out_dir, blender_exe=self.blender_exe)
                summary = _summarize_triage_profile(
                    profile,
                    run_id=run_id,
                    input_path=str(resolved_input),
                    work_dir=out_dir,
                )
                with self._lock:
                    if sid in self.stages:
                        self.stages[sid]["latest_triage"] = summary
                    job["status"] = "completed"
                    job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "completed", "mesh_count": summary["mesh_count"]}
                    job["result"] = summary
                    job["error"] = None
                    self._save_persisted()
                    job_copy = self._sanitize_job(job)
                self.add_log(
                    "TRIAGE",
                    f"[{run_id}] 分类完成：{summary['mesh_count']} 部件 · 标签={summary['asset_tags']} · 推荐路线={summary['recommended_retopo_route']}",
                )
                self.broadcast("state", self.snapshot_state())
                return {"job": job_copy, "profile": profile}
            except Exception as exc:
                with self._lock:
                    if job.get("status") != "cancelled":
                        job["status"] = "failed"
                        job["finished_at"] = now_iso()
                        job["progress"] = {"phase": "failed"}
                        job["error"] = str(exc)[:600]
                self.add_log("ERROR", f"[{run_id}] 资产分类失败: {exc}")
                self.broadcast("state", self.snapshot_state())
                raise

        if sync:
            return _worker()
        threading.Thread(target=lambda: _safe_run(_worker), daemon=True).start()
        return initial_job_copy

    def _inspect_retopo_progress_safe(self, work_dir: Path, max_iters: int) -> dict[str, Any] | None:
        try:
            progress = inspect_retopo_progress(work_dir, max_iters)
            return progress if isinstance(progress, dict) else None
        except Exception:
            return None

    _RETOPO_NON_TERMINAL_PHASES = frozenset({"queued", "initializing", "baseline_ready", "running_iteration"})

    def _apply_retopo_progress_locked(self, job: dict[str, Any], progress: dict[str, Any]) -> None:
        merged = copy.deepcopy(progress)
        status_val = job.get("status")
        phase_val = str(merged.get("phase") or "")
        result_obj = job.get("result")
        res_status = (
            result_obj["status"].strip()
            if isinstance(result_obj, dict) and isinstance(result_obj.get("status"), str)
            else ""
        )
        if status_val == "cancelled":
            merged["phase"] = "cancelled"
        elif status_val == "completed":
            if res_status == "dry_run":
                merged["phase"] = "dry_run"
            elif phase_val in self._RETOPO_NON_TERMINAL_PHASES or not phase_val:
                merged["phase"] = res_status or "completed"
        elif status_val == "failed":
            if phase_val in self._RETOPO_NON_TERMINAL_PHASES or not phase_val:
                merged["phase"] = res_status or "failed"
        job["progress"] = merged

    def _finalize_retopo_job(
        self,
        run_id: str,
        job: dict[str, Any],
        work_dir: Path,
        max_iters: int,
        rc: int,
        captured_lines: list[str],
    ) -> None:
        parsed_result: dict[str, Any] | None = None
        for candidate_name in ("delivery_scorecard.json", "failure_report.json"):
            report_path = work_dir / candidate_name
            if report_path.is_file():
                try:
                    loaded = json.loads(report_path.read_text(encoding="utf-8-sig"))
                    if isinstance(loaded, dict):
                        parsed_result = loaded
                        break
                except (OSError, json.JSONDecodeError):
                    pass
        if parsed_result is None:
            parsed_result = _extract_json_from_text("\n".join(captured_lines))

        refreshed_progress = self._inspect_retopo_progress_safe(work_dir, max_iters)
        res_status = (
            parsed_result["status"].strip()
            if isinstance(parsed_result, dict) and isinstance(parsed_result.get("status"), str)
            else ""
        )

        with self._lock:
            was_cancelled = job.get("status") == "cancelled"
            if was_cancelled:
                if not job.get("finished_at"):
                    job["finished_at"] = now_iso()
                if refreshed_progress is not None:
                    self._apply_retopo_progress_locked(job, refreshed_progress)
                else:
                    job["progress"]["phase"] = "cancelled"
            elif rc == 0:
                job["status"] = "completed"
                job["finished_at"] = now_iso()
                job["result"] = parsed_result
                job["error"] = None
                if refreshed_progress is not None:
                    self._apply_retopo_progress_locked(job, refreshed_progress)
                else:
                    job["progress"]["phase"] = res_status or "completed"
            else:
                job["status"] = "failed"
                job["finished_at"] = now_iso()
                job["result"] = parsed_result
                if isinstance(parsed_result, dict) and parsed_result.get("reason"):
                    job["error"] = str(parsed_result["reason"])[:600]
                elif job["log_tail"]:
                    job["error"] = " | ".join(job["log_tail"][-3:])[:600]
                else:
                    job["error"] = f"Retopo subprocess exited with code {rc}"
                if refreshed_progress is not None:
                    self._apply_retopo_progress_locked(job, refreshed_progress)
                else:
                    job["progress"]["phase"] = res_status or "failed"
            final_status = job["status"]

        if final_status == "cancelled":
            self.add_log("RETOPO", f"[{run_id}] 重拓扑任务已中止")
        elif final_status == "completed":
            self.add_log("RETOPO", f"[{run_id}] 重拓扑子进程完成（status={res_status or 'completed'}）")
        else:
            self.add_log("ERROR", f"[{run_id}] 重拓扑子进程失败（exit={rc}）")

    def start_retopo(
        self,
        stage_id: str | None = None,
        input_path: str = "",
        *,
        max_iters: int = 5,
        min_faces: int | None = None,
        max_faces: int | None = None,
        min_quad_ratio: float | None = None,
        min_valence4_ratio: float | None = None,
        pymeshlab_operation: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            sid = self._resolve_stage_locked(stage_id)
            raw_input = str(input_path or "").strip() or str(self.stages[sid].get("asset_path") or "").strip()
        resolved_input = _validate_asset_path(raw_input)

        max_iters_i = _check_int_param("max_iters", max_iters, min_val=1, max_val=12)
        min_faces_i = _check_int_param("min_faces", min_faces, min_val=1) if min_faces is not None else None
        max_faces_i = _check_int_param("max_faces", max_faces, min_val=1) if max_faces is not None else None
        eff_min = min_faces_i if min_faces_i is not None else DEFAULT_RETOPO_MIN_FACES
        eff_max = max_faces_i if max_faces_i is not None else DEFAULT_RETOPO_MAX_FACES
        if eff_min > eff_max:
            raise ValueError(f"Effective min_faces ({eff_min}) cannot exceed max_faces ({eff_max})")
        min_quad_f = _check_ratio_param("min_quad_ratio", min_quad_ratio) if min_quad_ratio is not None else None
        min_val4_f = (
            _check_ratio_param("min_valence4_ratio", min_valence4_ratio)
            if min_valence4_ratio is not None
            else None
        )
        pymeshlab_op: str | None = None
        if pymeshlab_operation is not None:
            if not isinstance(pymeshlab_operation, str) or pymeshlab_operation.strip() not in ALLOWED_PYMESHLAB_OPERATIONS:
                allowed_ops = ", ".join(sorted(ALLOWED_PYMESHLAB_OPERATIONS))
                raise ValueError(
                    f"Invalid pymeshlab_operation '{pymeshlab_operation}'. Expected one of: {allowed_ops}"
                )
            pymeshlab_op = pymeshlab_operation.strip()
        if not isinstance(dry_run, bool):
            raise ValueError("Parameter 'dry_run' must be a boolean")

        run_id = f"retopo_{sid}_{uuid.uuid4().hex[:6]}"
        work_dir = self.workspace_dir / "retopo" / run_id
        work_dir.mkdir(parents=True, exist_ok=True)
        cmd = _build_retopo_cmd(
            resolved_input,
            work_dir,
            max_iters=max_iters_i,
            min_faces=min_faces_i,
            max_faces=max_faces_i,
            min_quad_ratio=min_quad_f,
            min_valence4_ratio=min_val4_f,
            pymeshlab_operation=pymeshlab_op,
            dry_run=dry_run,
        )

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        if self.blender_exe:
            env["HELLO_3DNEKO_BLENDER_EXE"] = self.blender_exe

        job: dict[str, Any] = {
            "id": run_id,
            "kind": "retopo",
            "stage_id": sid,
            "status": "running",
            "input_path": str(resolved_input),
            "work_dir": str(work_dir),
            "max_iters": max_iters_i,
            "dry_run": dry_run,
            "started_at": now_iso(),
            "finished_at": None,
            "progress": {
                "phase": "queued",
                "current_iter": 0,
                "completed_iters": 0,
                "max_iters": max_iters_i,
                "latest_strategy": "",
                "best_score": None,
                "attempts": [],
            },
            "result": None,
            "error": None,
            "log_tail": [],
        }

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                **_popen_session_kwargs(),
            )
        except Exception as exc:
            job["status"] = "failed"
            job["finished_at"] = now_iso()
            job["progress"]["phase"] = "failed"
            job["error"] = str(exc)[:600]
            with self._lock:
                self.jobs[run_id] = job
            self.add_log("ERROR", f"[{run_id}] 启动重拓扑子进程失败: {exc}")
            self.broadcast("state", self.snapshot_state())
            raise

        with self._lock:
            self.jobs[run_id] = job
            self._active_procs[run_id] = proc
            initial_copy = self._sanitize_job(job)

        mode_label = "dry-run" if dry_run else f"max_iters={max_iters_i}"
        self.add_log("RETOPO", f"[{run_id}] 启动受控重拓扑子进程 ({resolved_input.name}, {mode_label})...")
        self.broadcast("state", self.snapshot_state())

        def _stream_retopo() -> None:
            captured_lines: list[str] = []
            try:
                assert proc.stdout is not None
                try:
                    for raw in proc.stdout:
                        line = raw.rstrip("\r\n")
                        if len(captured_lines) < 4000:
                            captured_lines.append(line)
                        stripped = line.strip()
                        if not stripped:
                            continue
                        with self._lock:
                            _append_job_log_locked(job, line)
                        if stripped not in ("{", "}", "[", "]", "},", "],"):
                            self.add_log("RETOPO", f"[{run_id}] {stripped[:240]}")
                finally:
                    proc.stdout.close()

                rc = proc.wait()
                with self._lock:
                    self._active_procs.pop(run_id, None)
                self._finalize_retopo_job(run_id, job, work_dir, max_iters_i, rc, captured_lines)
            except Exception as exc:
                with self._lock:
                    self._active_procs.pop(run_id, None)
                    if job.get("status") != "cancelled":
                        job["status"] = "failed"
                        job["finished_at"] = now_iso()
                        job["progress"]["phase"] = "failed"
                        job["error"] = str(exc)[:600]
                self.add_log("ERROR", f"[{run_id}] 重拓扑监控线程异常: {exc}")
            self.broadcast("state", self.snapshot_state())

        threading.Thread(target=_stream_retopo, daemon=True).start()
        return initial_copy

    def get_job_status(
        self,
        job_id: str | None = None,
        *,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        if job_id is not None:
            jid = str(job_id).strip()
            with self._lock:
                job = self.jobs.get(jid)
                if job is None:
                    raise KeyError(f"Job not found: {jid}")
                kind_val = job.get("kind")
                work_dir_str = str(job.get("work_dir") or "").strip()
                max_iters_val = int((job.get("progress") or {}).get("max_iters") or job.get("max_iters") or 5)
            if kind_val == "retopo" and work_dir_str:
                progress = self._inspect_retopo_progress_safe(Path(work_dir_str), max_iters_val)
                if progress is not None:
                    with self._lock:
                        if jid in self.jobs:
                            self._apply_retopo_progress_locked(self.jobs[jid], progress)
            with self._lock:
                return {"job": self._sanitize_job(self.jobs[jid])}

        limit_i = _check_int_param("limit", limit, min_val=1, max_val=50)
        kind_filter = str(kind).strip() if kind is not None and str(kind).strip() else None
        status_filter = str(status).strip() if status is not None and str(status).strip() else None

        retopo_targets: list[tuple[str, Path, int]] = []
        with self._lock:
            matched_ids: list[str] = []
            for jid, job in self.jobs.items():
                if kind_filter is not None and job.get("kind") != kind_filter:
                    continue
                if status_filter is not None and job.get("status") != status_filter:
                    continue
                matched_ids.append(jid)
            selected_ids = matched_ids[-limit_i:]
            for jid in selected_ids:
                job = self.jobs[jid]
                if job.get("kind") == "retopo" and job.get("work_dir"):
                    max_iters_val = int((job.get("progress") or {}).get("max_iters") or job.get("max_iters") or 5)
                    retopo_targets.append((jid, Path(str(job["work_dir"])), max_iters_val))

        refreshed: list[tuple[str, dict[str, Any]]] = []
        for jid, wdir, max_iters_val in retopo_targets:
            progress = self._inspect_retopo_progress_safe(wdir, max_iters_val)
            if progress is not None:
                refreshed.append((jid, progress))

        with self._lock:
            for jid, progress in refreshed:
                if jid in self.jobs:
                    self._apply_retopo_progress_locked(self.jobs[jid], progress)
            items = [self._sanitize_job(self.jobs[jid]) for jid in selected_ids if jid in self.jobs]
        return {"count": len(items), "jobs": items}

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

    # --- Real BYOA Agent Dispatcher ---
    def build_task_pack(self, stage_id: str, instruction: str = "") -> tuple[str, dict[str, Any]]:
        with self._lock:
            st = self.stages[stage_id]
            ag = self.get_agent(self.active_agent) or self.list_agents()[0]
            selected_tickets = [t for t in st["tickets"] if t.get("checked", True)]
            latest_render = st.get("latest_render")
        payload = {
            "schema": "hello-3dneko-studio/v1",
            "stage_id": stage_id,
            "stage_title": st["title"],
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
        lines = [
            "[Hello 3DNeko Studio · Agent Task Pack]",
            f"Stage: {st['title']}",
            f"Asset: {payload['asset_path']}",
            f"Headless Blender: {self.blender_info.get('version')} ({self.blender_info.get('cycles_device')})",
            "",
            f"Visual Pin Tickets ({len(selected_tickets)}):",
        ]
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
        if agent_id:
            self.select_agent(agent_id)
        ag = self.get_agent(self.active_agent)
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
        with self._lock:
            self.jobs[job_id] = job

        if ag["kind"] == "mcp":
            with self._lock:
                self.mcp_queue.append({"job_id": job_id, "prompt": prompt_text, "payload": payload})
                job["status"] = "waiting_mcp_consumer"
                job["progress"]["phase"] = "waiting_mcp_consumer"
                job_copy = self._sanitize_job(job)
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
        raw_cmd = str(ag.get("command", "")).strip()
        tokens = _split_cli(raw_cmd)
        if not tokens:
            raise ValueError("Agent CLI command is empty")

        exe = shutil.which(tokens[0]) or (tokens[0] if Path(tokens[0]).is_file() else "")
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

        uses_placeholder = any("{prompt}" in tok for tok in tokens[1:])
        argv = self._inject_model_flag(ag["id"], [exe] + [tok.replace("{prompt}", prompt_text) for tok in tokens[1:]])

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
                with self._lock:
                    self._active_procs.pop(job_id, None)
                    if job.get("status") != "cancelled":
                        final_st = "completed" if rc == 0 else f"exited_{rc}"
                        job["status"] = final_st
                        job["progress"]["phase"] = final_st
                        job["finished_at"] = now_iso()
                        if rc != 0:
                            job["error"] = f"Agent CLI exited with code {rc}"
                self.add_log("AGENT", f"[{job_id}] {ag['name']} 执行结束（exit={rc}）")
            except Exception as exc:
                with self._lock:
                    self._active_procs.pop(job_id, None)
                    if job.get("status") != "cancelled":
                        job["status"] = "failed"
                        job["progress"]["phase"] = "failed"
                        job["error"] = str(exc)[:600]
                        job["finished_at"] = now_iso()
                self.add_log("ERROR", f"[{job_id}] 启动 {ag['name']} 失败: {exc}")
            self.broadcast("state", self.snapshot_state())

        threading.Thread(target=_run_cli, daemon=True).start()
        return {"job": job_copy, "prompt": prompt_text, "payload": payload}

    def ping_agent(self, agent_id: str | None = None, message: str = "") -> dict[str, Any]:
        target_id = agent_id or self.active_agent
        ag = self.get_agent(target_id)
        if ag is None:
            raise KeyError(f"Agent not found: {target_id}")

        prompt = (message or "你好，请用一句简短中文回复确认已连上 Hello 3DNeko Studio。").strip()
        t0 = time.perf_counter()

        if ag["kind"] == "mcp":
            rpc = self.handle_mcp_rpc({"jsonrpc": "2.0", "id": "ping", "method": "tools/list", "params": {}})
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            tools = (rpc or {}).get("result", {}).get("tools", [])
            res = {
                "ok": True,
                "agent_id": ag["id"],
                "agent_name": ag["name"],
                "latency_ms": latency_ms,
                "reply": f"MCP JSON-RPC 2.0 握手通过，共暴露 {len(tools)} 个实时工具。",
                "tested_at": now_iso(),
            }
        elif ag["kind"] == "manual":
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            res = {
                "ok": True,
                "agent_id": ag["id"],
                "agent_name": ag["name"],
                "latency_ms": latency_ms,
                "reply": "零密钥手动接力通道已就绪，随时可复制结构化任务包。",
                "tested_at": now_iso(),
            }
        else:
            tokens = _split_cli(str(ag.get("command", "")))
            if not tokens:
                raise ValueError("Agent CLI command is empty")
            exe = shutil.which(tokens[0]) or (tokens[0] if Path(tokens[0]).is_file() else "")
            if not exe:
                raise FileNotFoundError(f"CLI executable not found in PATH: {tokens[0]}")

            uses_placeholder = any("{prompt}" in tok for tok in tokens[1:])
            argv = self._inject_model_flag(ag["id"], [exe] + [tok.replace("{prompt}", prompt) for tok in tokens[1:]])
            self.add_log("PING", f"正在向 {ag['name']} 发送实机握手消息：“{prompt}”...")
            try:
                run_kwargs: dict[str, Any] = {
                    "cwd": str(REPO_ROOT),
                    "capture_output": True,
                    "text": True,
                    "encoding": "utf-8",
                    "errors": "replace",
                    "timeout": 75,
                    "check": False,
                }
                if uses_placeholder:
                    run_kwargs["stdin"] = subprocess.DEVNULL
                else:
                    run_kwargs["input"] = prompt + "\n"
                proc = subprocess.run(argv, **run_kwargs)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                raw_out = (proc.stdout or "").strip() or (proc.stderr or "").strip()
                clean_out = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw_out).strip()
                ok = proc.returncode == 0 and bool(clean_out)
                res = {
                    "ok": ok,
                    "agent_id": ag["id"],
                    "agent_name": ag["name"],
                    "latency_ms": latency_ms,
                    "exit_code": proc.returncode,
                    "reply": clean_out[:480] if clean_out else f"进程退出码 {proc.returncode}（无文本输出）",
                    "tested_at": now_iso(),
                }
            except subprocess.TimeoutExpired:
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                res = {
                    "ok": False,
                    "agent_id": ag["id"],
                    "agent_name": ag["name"],
                    "latency_ms": latency_ms,
                    "reply": "握手超时（>75s），请检查该 Agent 的网络或登录状态。",
                    "tested_at": now_iso(),
                }

        with self._lock:
            self.last_handshake = res
        tag = "HANDSHAKE" if res["ok"] else "WARN"
        self.add_log(tag, f"{ag['name']} {'握手成功' if res['ok'] else '握手失败'} ({res['latency_ms']} ms) -> {res['reply'][:220]}")
        self.broadcast("state", self.snapshot_state())
        return res

    def cancel_job(self, job_id: str) -> bool:
        with self._lock:
            proc = self._active_procs.pop(job_id, None)
            if proc is None:
                return False
            poll_fn = getattr(proc, "poll", None)
            if callable(poll_fn) and poll_fn() is not None:
                return False
            if job_id in self.jobs:
                job = self.jobs[job_id]
                job["status"] = "cancelled"
                job["finished_at"] = now_iso()
                progress = job.get("progress")
                if isinstance(progress, dict):
                    progress["phase"] = "cancelled"
                else:
                    job["progress"] = {"phase": "cancelled"}
        _terminate_process_tree(proc)
        self.add_log("CANCEL", f"已中止运行中的任务：{job_id}")
        self.broadcast("state", self.snapshot_state())
        return True

    # --- Built-in MCP JSON-RPC 2.0 Handler ---
    def handle_mcp_rpc(self, body: Any) -> dict[str, Any] | None:
        return _dispatch_mcp_rpc(self, body)


def _safe_run(fn) -> None:
    try:
        fn()
    except Exception:
        pass


def make_handler(manager: StudioStateManager):
    class StudioHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, status: int, obj: Any) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _read_json(self) -> Any:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8")) if raw else {}

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path in ("/", "/index.html"):
                html = UI_HTML_PATH.read_bytes()
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html)
                return

            if path == "/api/state":
                self._send_json(HTTPStatus.OK, manager.snapshot_state())
                return

            if path == "/api/agents":
                self._send_json(HTTPStatus.OK, {"active": manager.active_agent, "agents": manager.list_agents()})
                return

            if path == "/api/blender/status":
                self._send_json(HTTPStatus.OK, manager.blender_info)
                return

            if path == "/api/events":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                q = manager.register_sse()
                try:
                    init_msg = f"event: state\ndata: {json.dumps(manager.snapshot_state(), ensure_ascii=False)}\n\n"
                    self.wfile.write(init_msg.encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            pkt = q.get(timeout=15.0)
                            frame = f"event: {pkt['event']}\ndata: {json.dumps(pkt['data'], ensure_ascii=False)}\n\n"
                            self.wfile.write(frame.encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    manager.unregister_sse(q)
                return

            if path.startswith("/api/renders/"):
                parts = path[len("/api/renders/") :].split("/")
                if len(parts) == 2 and all(SAFE_NAME_RE.match(p) for p in parts):
                    target = (manager.workspace_dir / "renders" / parts[0] / parts[1]).resolve()
                    renders_root = (manager.workspace_dir / "renders").resolve()
                    if renders_root in target.parents and target.is_file():
                        ctype = "image/png" if target.suffix.lower() == ".png" else "application/json; charset=utf-8"
                        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "render file not found"})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                if path == "/mcp":
                    try:
                        body = self._read_json()
                    except json.JSONDecodeError as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                        )
                        return
                    rpc_resp = manager.handle_mcp_rpc(body)
                    if rpc_resp is None:
                        self.send_response(HTTPStatus.NO_CONTENT)
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        return
                    self._send_json(HTTPStatus.OK, rpc_resp)
                    return

                body = self._read_json()

                if path == "/api/stage/select":
                    self._send_json(HTTPStatus.OK, manager.select_stage(str(body.get("stage_id", ""))))
                    return

                if path == "/api/agents/select":
                    self._send_json(HTTPStatus.OK, manager.select_agent(str(body.get("agent_id", ""))))
                    return

                if path == "/api/agents":
                    self._send_json(HTTPStatus.OK, manager.upsert_custom_agent(body))
                    return

                if path == "/api/agents/ping":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.ping_agent(
                            agent_id=body.get("agent_id"),
                            message=str(body.get("message", "")),
                        ),
                    )
                    return

                if path == "/api/models/probe":
                    self._send_json(HTTPStatus.OK, {"probed": _probe_local_models(), "state": manager.snapshot_state()})
                    return

                if path == "/api/preferences":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.set_preferences(
                            lang=body.get("lang"),
                            agent_id=body.get("agent_id"),
                            model=body.get("model"),
                            effort=body.get("effort"),
                        ),
                    )
                    return

                if path == "/api/onboarding/complete":
                    self._send_json(HTTPStatus.OK, manager.complete_onboarding())
                    return

                if path == "/api/onboarding/reset":
                    self._send_json(HTTPStatus.OK, manager.reset_onboarding())
                    return

                if path == "/api/tickets":
                    self._send_json(HTTPStatus.OK, manager.add_ticket(body))
                    return

                if path == "/api/gate":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.update_gate(
                            stage_id=str(body.get("stage_id") or manager.active_stage),
                            decision=str(body.get("decision", "")),
                            check_index=body.get("check_index"),
                            check_val=body.get("check_val"),
                        ),
                    )
                    return

                if path == "/api/blender/probe":
                    self._send_json(HTTPStatus.OK, manager.run_blender_probe())
                    return

                if path == "/api/blender/render":
                    job = manager.start_blender_preview(
                        stage_id=str(body.get("stage_id") or manager.active_stage),
                        input_path=str(body.get("input_path", "")),
                        res=int(body.get("res", 512)),
                        samples=int(body.get("samples", 12)),
                        sync=bool(body.get("sync", False)),
                    )
                    self._send_json(HTTPStatus.OK, job)
                    return

                if path == "/api/blender/triage":
                    res = manager.start_triage(
                        stage_id=str(body.get("stage_id") or manager.active_stage),
                        input_path=str(body.get("input_path", "")),
                        sync=True,
                    )
                    self._send_json(HTTPStatus.OK, res["profile"])
                    return

                if path == "/api/dispatch":
                    res = manager.dispatch_to_agent(
                        stage_id=str(body.get("stage_id") or manager.active_stage),
                        agent_id=body.get("agent_id"),
                        instruction=str(body.get("instruction", "")),
                        mode=str(body.get("mode", "dry_run")),
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                    job_id = path[len("/api/jobs/") : -len("/cancel")]
                    self._send_json(HTTPStatus.OK, {"cancelled": manager.cancel_job(job_id)})
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_PATCH(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                if path.startswith("/api/tickets/"):
                    parts = path[len("/api/tickets/") :].split("/")
                    if len(parts) == 2:
                        self._send_json(HTTPStatus.OK, manager.update_ticket(parts[0], parts[1], body))
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_DELETE(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                if path.startswith("/api/tickets/"):
                    parts = path[len("/api/tickets/") :].split("/")
                    if len(parts) == 2:
                        self._send_json(HTTPStatus.OK, {"deleted": manager.delete_ticket(parts[0], parts[1])})
                        return
                if path.startswith("/api/agents/"):
                    aid = path[len("/api/agents/") :]
                    self._send_json(HTTPStatus.OK, {"deleted": manager.delete_custom_agent(aid)})
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return StudioHandler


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
