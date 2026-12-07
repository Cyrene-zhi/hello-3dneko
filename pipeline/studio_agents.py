"""Discovery and handshake helpers for Studio's BYOA integrations."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pipeline.config import REPO_ROOT, now_iso

if TYPE_CHECKING:
    from pipeline.studio_server import StudioStateManager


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


def ping_agent(
    self: StudioStateManager, agent_id: str | None, message: str, *,
    split_cli: Callable[[str], list[str]],
) -> dict[str, Any]:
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
        tokens = split_cli(str(ag.get("command", "")))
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
