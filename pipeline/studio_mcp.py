"""Lightweight Stdio MCP server forwarding tool calls to a running Hello 3DNeko Studio instance.

Strictly MIT-licensed and zero third-party dependencies (standard library only).
Allows any MCP-compatible AI Agent (Antigravity, Claude Code, Cursor, etc.) to
connect directly to Hello 3DNeko Studio, read visual pin tickets, trigger headless
Blender previews, push live logs, and submit new candidate assets.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from typing import Any


def _post_json(url: str, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_stdio_mcp(studio_url: str = "http://127.0.0.1:8765") -> int:
    """Line-delimited JSON-RPC 2.0 Stdio bridge to `<studio_url>/mcp`."""
    endpoint = studio_url.rstrip("/") + "/mcp"
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req_id: Any = None
        try:
            message = json.loads(line)
            req_id = message.get("id")
            if message.get("method") == "notifications/initialized":
                continue
            response = _post_json(endpoint, message, timeout=180.0)
        except urllib.error.URLError as exc:
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": f"Studio server unreachable at {endpoint}: {exc}"},
            }
        except Exception as exc:
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }
        if req_id is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0
