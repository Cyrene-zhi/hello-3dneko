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
from collections.abc import Callable, Iterable
from typing import Any, TextIO


def _post_json(url: str, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any] | None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", None)
        if status is None and hasattr(resp, "getcode"):
            status = resp.getcode()
        raw = resp.read()
        if status == 204 or not raw:
            return None
        text = raw.decode("utf-8").strip() if isinstance(raw, (bytes, bytearray)) else str(raw).strip()
        if not text:
            return None
        return json.loads(text)


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


def _extract_jsonrpc_error(exc: urllib.error.HTTPError) -> dict[str, Any] | None:
    """Return parsed JSON-RPC error payload from an HTTPError body if valid, else None."""
    try:
        raw = exc.read()
    except Exception:
        return None
    if not raw:
        return None
    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
        payload = json.loads(text)
    except Exception:
        return None
    if isinstance(payload, dict) and "jsonrpc" in payload and isinstance(payload.get("error"), dict):
        return payload
    return None


def process_mcp_line(
    raw_line: str,
    endpoint: str,
    *,
    post_fn: Callable[..., dict[str, Any] | None] = _post_json,
    timeout: float = 180.0,
) -> dict[str, Any] | None:
    """Process one line-delimited JSON-RPC 2.0 frame and return a response dict or None."""
    line = raw_line.strip()
    if not line:
        return None

    try:
        req = json.loads(line)
    except (json.JSONDecodeError, ValueError) as exc:
        return _rpc_error(None, -32700, f"Parse error: {exc}")

    if not isinstance(req, dict):
        return _rpc_error(None, -32600, "Invalid Request: expected JSON object")

    req_id = req.get("id")
    if req.get("jsonrpc") != "2.0":
        return _rpc_error(req_id, -32600, "Invalid Request: jsonrpc must be '2.0'")

    method = req.get("method")
    if not isinstance(method, str) or not method.strip():
        return _rpc_error(req_id, -32600, "Invalid Request: method must be a non-empty string")

    if "id" not in req:
        if method != "notifications/initialized":
            try:
                post_fn(endpoint, req, timeout=timeout)
            except Exception:
                pass
        return None

    try:
        return post_fn(endpoint, req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        parsed_err = _extract_jsonrpc_error(exc)
        if parsed_err is not None:
            return parsed_err
        return _rpc_error(req_id, -32001, f"Studio server HTTP {exc.code} at {endpoint}: {exc.reason}")
    except urllib.error.URLError as exc:
        return _rpc_error(req_id, -32001, f"Studio server unreachable at {endpoint}: {exc}")
    except Exception as exc:
        return _rpc_error(req_id, -32603, str(exc))


def run_stdio_mcp(
    studio_url: str = "http://127.0.0.1:8765",
    *,
    in_stream: Iterable[str] | None = None,
    out_stream: TextIO | None = None,
) -> int:
    """Line-delimited JSON-RPC 2.0 Stdio bridge to `<studio_url>/mcp`."""
    endpoint = studio_url.rstrip("/") + "/mcp"
    reader = sys.stdin if in_stream is None else in_stream
    writer = sys.stdout if out_stream is None else out_stream
    for raw_line in reader:
        response = process_mcp_line(raw_line, endpoint, post_fn=_post_json, timeout=180.0)
        if response is not None:
            try:
                writer.write(json.dumps(response, ensure_ascii=False) + "\n")
            except UnicodeEncodeError:
                writer.write(json.dumps(response, ensure_ascii=True) + "\n")
            writer.flush()
    return 0
