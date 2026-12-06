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

import json
import os
import queue
import re
import shlex
import shutil
import subprocess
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

PREVIEW_WORKER_SCRIPT = REPO_ROOT / "blender_scripts" / "studio_preview_worker.py"
UI_HTML_PATH = Path(__file__).resolve().parent / "studio_ui.html"
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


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
                        for key in ("status", "status_text", "tickets", "gate_checks", "asset_path", "latest_render"):
                            if key in sdata:
                                self.stages[sid][key] = sdata[key]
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

    def snapshot_state(self) -> dict[str, Any]:
        with self._lock:
            agents = self.list_agents()
            if not any(a["id"] == self.active_agent for a in agents):
                self.active_agent = "mcp_bridge"
            return {
                "active_stage": self.active_stage,
                "active_agent": self.active_agent,
                "active_models": self.active_models,
                "active_efforts": self.active_efforts,
                "lang": self.lang,
                "onboarding_completed": self.onboarding_completed,
                "onboarding_checks": self._onboarding_checks(),
                "blender": self.blender_info,
                "agents": agents,
                "stages": self.stages,
                "logs": self.logs[:60],
                "mcp_queue_len": len(self.mcp_queue),
                "last_handshake": self.last_handshake,
                "active_jobs": [
                    {k: v for k, v in job.items() if k != "proc"}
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

    def add_ticket(self, body: dict[str, Any]) -> dict[str, Any]:
        stage_id = str(body.get("stage_id") or self.active_stage)
        with self._lock:
            if stage_id not in self.stages:
                raise KeyError(f"Unknown stage: {stage_id}")
            stage = self.stages[stage_id]
            note = str(body.get("note", "")).strip()
            if not note:
                raise ValueError("Ticket note cannot be empty")
            ticket = {
                "id": f"{stage['short']}-{len(stage['tickets']) + 1}-{uuid.uuid4().hex[:3]}",
                "part": str(body.get("part", "Outer_Robe")),
                "pose": str(body.get("pose", stage.get("default_pose", "rest"))),
                "yaw": int(body.get("yaw", 0)),
                "pitch": int(body.get("pitch", 10)),
                "x": max(2, min(98, int(body.get("x", 50)))),
                "y": max(2, min(98, int(body.get("y", 50)))),
                "note": note,
                "checked": True,
                "created_at": now_iso(),
            }
            stage["tickets"].append(ticket)
            self._save_persisted()
        self.add_log("PIN", f"新建视觉工单 {ticket['id']} ({ticket['part']} @ {ticket['pose']}): {note}")
        self.broadcast("state", self.snapshot_state())
        return ticket

    def update_ticket(self, stage_id: str, ticket_id: str, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            stage = self.stages[stage_id]
            for t in stage["tickets"]:
                if t["id"] == ticket_id:
                    if "checked" in body:
                        t["checked"] = bool(body["checked"])
                    if "note" in body and str(body["note"]).strip():
                        t["note"] = str(body["note"]).strip()
                    self._save_persisted()
                    self.broadcast("state", self.snapshot_state())
                    return t
        raise KeyError(f"Ticket not found: {ticket_id}")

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
        stage_id: str,
        input_path: str = "",
        res: int = 512,
        samples: int = 12,
        sync: bool = False,
    ) -> dict[str, Any]:
        blender_path = require_blender(self.blender_exe)
        run_id = f"render_{stage_id}_{uuid.uuid4().hex[:6]}"
        out_dir = self.workspace_dir / "renders" / run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        res = max(256, min(1024, int(res)))
        samples = max(4, min(64, int(samples)))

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
            str(res),
            "--samples",
            str(samples),
        ]
        if input_path.strip():
            cmd.extend(["--input", input_path.strip()])

        job = {
            "id": run_id,
            "kind": "blender_preview",
            "stage_id": stage_id,
            "status": "running",
            "started_at": now_iso(),
            "finished_at": None,
            "result": None,
        }
        with self._lock:
            self.jobs[run_id] = job
            if input_path.strip() and stage_id in self.stages:
                self.stages[stage_id]["asset_path"] = input_path.strip()

        def _worker() -> dict[str, Any]:
            source_label = Path(input_path).name if input_path.strip() else "内置开源 Demo 3D 网格"
            self.add_log("BLENDER", f"[{run_id}] 启动无头 Blender 渲染 ({source_label}, {res}px, {samples} spp)...")
            self.broadcast("state", self.snapshot_state())
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            with self._lock:
                self._active_procs[run_id] = proc

            assert proc.stdout is not None
            try:
                for raw in proc.stdout:
                    line = raw.strip()
                    if not line:
                        continue
                    if any(tok in line for tok in ("Saved:", "Error", "Traceback", "Cycles", "Blender ")):
                        self.add_log("BLENDER", line[:240])
            finally:
                proc.stdout.close()

            rc = proc.wait()
            with self._lock:
                self._active_procs.pop(run_id, None)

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
                    if stage_id in self.stages:
                        self.stages[stage_id]["latest_render"] = render_bundle
                        s = report.get("summary", {})
                        self.stages[stage_id]["metrics"] = [
                            {"label": "无头实测面数", "val": f"{s.get('face_count', 0):,}", "ref": f"{s.get('mesh_count', 0)} 部件", "ok": True},
                            {"label": "四边面率", "val": f"{s.get('quad_pct', 0)}%", "ref": "≥ 95.0%", "ok": s.get("quad_pct", 0) >= 95.0},
                            {"label": "非流形边", "val": str(s.get("non_manifold_edges", 0)), "ref": "目标 0", "ok": s.get("non_manifold_edges", 0) == 0},
                            {"label": "Cycles 耗时", "val": f"{report.get('elapsed_seconds', 0)}s", "ref": report.get("cycles_device", "CPU"), "ok": True},
                        ]
                    job["status"] = "completed"
                    job["finished_at"] = now_iso()
                    job["result"] = render_bundle
                    self._save_persisted()
                self.add_log(
                    "BLENDER",
                    f"[{run_id}] 无头渲染完成（{report.get('elapsed_seconds')}s · {report.get('summary', {}).get('face_count', 0)} 面 · {report.get('cycles_device')}），3 张实拍图已回传视口",
                )
                self.broadcast("render_complete", {"stage_id": stage_id, "render": render_bundle})
                self.broadcast("state", self.snapshot_state())
                return render_bundle

            with self._lock:
                job["status"] = "failed"
                job["finished_at"] = now_iso()
            self.add_log("ERROR", f"[{run_id}] 无头 Blender 渲染退出码 {rc}")
            self.broadcast("state", self.snapshot_state())
            raise RuntimeError(f"Blender render failed with exit code {rc}")

        if sync:
            return _worker()
        threading.Thread(target=lambda: _safe_run(_worker), daemon=True).start()
        return job

    def start_triage(self, stage_id: str, input_path: str) -> dict[str, Any]:
        if not input_path or not Path(input_path).is_file():
            raise FileNotFoundError("Please provide an existing .blend or .glb asset path for triage")
        run_id = f"triage_{uuid.uuid4().hex[:6]}"
        out_dir = self.workspace_dir / "triage" / run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        self.add_log("TRIAGE", f"正在调用无头 Blender 对 {Path(input_path).name} 执行逐件拓扑分类...")
        profile = triage_asset(input_path, out_dir, blender_exe=self.blender_exe)
        tags = profile.get("asset_tags", [])
        self.add_log("TRIAGE", f"分类完成：标签={tags}，推荐管线={profile.get('recommended_route', 'default')}")
        self.broadcast("state", self.snapshot_state())
        return profile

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
        job = {
            "id": job_id,
            "kind": f"agent_{ag['kind']}",
            "agent_id": ag["id"],
            "agent_name": ag["name"],
            "stage_id": stage_id,
            "mode": mode,
            "status": "queued",
            "started_at": now_iso(),
            "finished_at": None,
        }
        with self._lock:
            self.jobs[job_id] = job

        if ag["kind"] == "mcp":
            with self._lock:
                self.mcp_queue.append({"job_id": job_id, "prompt": prompt_text, "payload": payload})
                job["status"] = "waiting_mcp_consumer"
            self.add_log(
                "MCP",
                f"[{job_id}] 已将 {len(payload['visual_tickets'])} 条视觉工单推入 MCP 队列，等待外部 Agent 调用 studio_list_tickets / studio_pull_dispatch",
            )
            self.broadcast("state", self.snapshot_state())
            return {"job": job, "prompt": prompt_text, "payload": payload}

        if ag["kind"] == "manual":
            with self._lock:
                job["status"] = "ready_for_copy"
                job["finished_at"] = now_iso()
            self.add_log("PACK", f"[{job_id}] 已生成零密钥任务接力包（{len(payload['visual_tickets'])} 条工单）")
            self.broadcast("state", self.snapshot_state())
            return {"job": job, "prompt": prompt_text, "payload": payload}

        # CLI Agent execution
        raw_cmd = str(ag.get("command", "")).strip()
        tokens = _split_cli(raw_cmd)
        if not tokens:
            raise ValueError("Agent CLI command is empty")

        exe = shutil.which(tokens[0]) or (tokens[0] if Path(tokens[0]).is_file() else "")
        if not exe:
            with self._lock:
                job["status"] = "unavailable"
                job["finished_at"] = now_iso()
            msg = f"未在本机 PATH 中找到命令 `{tokens[0]}`，请先安装或切换到其他 Agent"
            self.add_log("WARN", msg)
            self.broadcast("state", self.snapshot_state())
            return {"job": job, "error": msg, "prompt": prompt_text, "payload": payload}

        uses_placeholder = any("{prompt}" in tok for tok in tokens[1:])
        argv = self._inject_model_flag(ag["id"], [exe] + [tok.replace("{prompt}", prompt_text) for tok in tokens[1:]])

        if mode != "live":
            with self._lock:
                job["status"] = "dry_run_ok"
                job["finished_at"] = now_iso()
            self.add_log(
                "DRYRUN",
                f"[{job_id}] 通道校验通过：{ag['name']} ({_sanitize_exe_label(exe)}) 已就绪；切换「实机执行」即可真正拉起流式运行",
            )
            self.broadcast("state", self.snapshot_state())
            return {"job": job, "prompt": prompt_text, "payload": payload}

        # Real streaming CLI execution
        with self._lock:
            job["status"] = "running"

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
                            self.add_log(ag["name"][:10].upper(), line[:300])
                finally:
                    proc.stdout.close()
                rc = proc.wait()
                with self._lock:
                    self._active_procs.pop(job_id, None)
                    job["status"] = "completed" if rc == 0 else f"exited_{rc}"
                    job["finished_at"] = now_iso()
                self.add_log("AGENT", f"[{job_id}] {ag['name']} 执行结束（exit={rc}）")
            except Exception as exc:
                with self._lock:
                    self._active_procs.pop(job_id, None)
                    job["status"] = "failed"
                    job["finished_at"] = now_iso()
                self.add_log("ERROR", f"[{job_id}] 启动 {ag['name']} 失败: {exc}")
            self.broadcast("state", self.snapshot_state())

        threading.Thread(target=_run_cli, daemon=True).start()
        return {"job": job, "prompt": prompt_text, "payload": payload}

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
            tools = rpc.get("result", {}).get("tools", [])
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
            proc.terminate()
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "cancelled"
                self.jobs[job_id]["finished_at"] = now_iso()
        self.add_log("CANCEL", f"已中止运行中的任务：{job_id}")
        self.broadcast("state", self.snapshot_state())
        return True

    # --- Built-in MCP JSON-RPC 2.0 Handler ---
    def handle_mcp_rpc(self, body: dict[str, Any]) -> dict[str, Any]:
        req_id = body.get("id")
        method = body.get("method", "")
        params = body.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "hello-3dneko-studio", "version": "1.0.0"},
                    "capabilities": {"tools": {}},
                },
            }

        if method == "tools/list":
            tools = [
                {
                    "name": "studio_get_state",
                    "description": "Read current Hello 3DNeko Studio stage, active agent, headless Blender status, and visual metrics.",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "studio_list_tickets",
                    "description": "List visual pin tickets created by the user on the Studio viewport.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"stage_id": {"type": "string", "description": "Optional stage id (s1..s4)"}},
                    },
                },
                {
                    "name": "studio_add_log",
                    "description": "Push a live progress message into the Studio UI stream panel.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "tag": {"type": "string"},
                            "message": {"type": "string"},
                        },
                        "required": ["message"],
                    },
                },
                {
                    "name": "studio_trigger_blender_preview",
                    "description": "Run headless Blender to inspect and render front/3-4/back previews into the Studio stage.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "stage_id": {"type": "string"},
                            "input_path": {"type": "string"},
                            "res": {"type": "integer"},
                            "samples": {"type": "integer"},
                        },
                    },
                },
                {
                    "name": "studio_submit_candidate",
                    "description": "Register a newly produced candidate model path/summary and wake the Studio approval gate.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "stage_id": {"type": "string"},
                            "candidate_name": {"type": "string"},
                            "summary": {"type": "string"},
                        },
                        "required": ["candidate_name"],
                    },
                },
            ]
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

        if method == "tools/call":
            tool_name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                if tool_name == "studio_get_state":
                    data = self.snapshot_state()
                elif tool_name == "studio_list_tickets":
                    sid = args.get("stage_id") or self.active_stage
                    data = {"stage_id": sid, "tickets": self.stages[sid]["tickets"], "mcp_queue": self.mcp_queue}
                elif tool_name == "studio_add_log":
                    data = self.add_log(str(args.get("tag") or "MCP-AGENT"), str(args["message"]))
                elif tool_name == "studio_trigger_blender_preview":
                    sid = str(args.get("stage_id") or self.active_stage)
                    data = self.start_blender_preview(
                        stage_id=sid,
                        input_path=str(args.get("input_path", "")),
                        res=int(args.get("res", 512)),
                        samples=int(args.get("samples", 12)),
                        sync=True,
                    )
                elif tool_name == "studio_submit_candidate":
                    sid = str(args.get("stage_id") or self.active_stage)
                    cname = str(args["candidate_name"])
                    summary = str(args.get("summary") or "MCP Agent 提交的新候选模型")
                    with self._lock:
                        st = self.stages[sid]
                        for sn in st["snapshots"]:
                            sn["active"] = False
                        st["snapshots"].insert(0, {"id": f"mcp_{uuid.uuid4().hex[:5]}", "name": cname, "meta": summary, "active": True})
                        st["status"] = "pending"
                        st["status_text"] = "待人工签收"
                        self._save_persisted()
                    self.add_log("MCP-SUBMIT", f"外部 Agent 提交新候选：{cname} — {summary}")
                    self.broadcast("state", self.snapshot_state())
                    data = {"ok": True, "stage_id": sid, "candidate": cname}
                else:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
                    }
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}]},
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": str(exc)},
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
        }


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

        def _read_json(self) -> dict[str, Any]:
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
                body = self._read_json()

                if path == "/mcp":
                    self._send_json(HTTPStatus.OK, manager.handle_mcp_rpc(body))
                    return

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
                    )
                    self._send_json(HTTPStatus.OK, res)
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
