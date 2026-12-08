"""HTTP routing, static UI delivery, and server-sent events for Studio."""

from __future__ import annotations

import json
import queue
import re
import urllib.parse
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pipeline.studio_glossary import search_glossary
from pipeline.studio_jobs import StageEditError
from pipeline.studio_turnaround import build_turnaround_prompt

if TYPE_CHECKING:
    from pipeline.studio_server import StudioStateManager

UI_ROOT_DIR = Path(__file__).resolve().parent.parent / "frontend"
UI_HTML_PATH = UI_ROOT_DIR / "index.html"
UI_STATIC_DIR = UI_ROOT_DIR
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_INCLUDE_RE = re.compile(r"<!--\s*@include\s+([A-Za-z0-9._/-]+)\s*-->")
_STATIC_CONTENT_TYPES = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
}


def render_ui_html(index_path: Path) -> bytes:
    """Load index.html and inline local <!-- @include views/... --> partials safely."""
    root = index_path.resolve().parent
    raw = index_path.read_text(encoding="utf-8")

    def _replace(match: re.Match[str]) -> str:
        rel = match.group(1)
        parts = [p for p in rel.split("/") if p]
        if (
            not parts
            or "\\" in rel
            or rel.startswith("/")
            or any(p in (".", "..") or not SAFE_NAME_RE.match(p) for p in parts)
        ):
            raise ValueError(f"Invalid UI partial include path: {rel}")
        target = root.joinpath(*parts).resolve()
        if root not in target.parents or not target.is_file():
            raise FileNotFoundError(f"UI partial not found: {rel}")
        return target.read_text(encoding="utf-8")

    rendered = raw
    for _ in range(4):
        next_rendered = _INCLUDE_RE.sub(_replace, rendered)
        if next_rendered == rendered:
            break
        rendered = next_rendered
    return rendered.encode("utf-8")


def make_handler(
    manager: StudioStateManager,
    *,
    ui_html_path: Callable[[], Path],
    safe_name_re: Callable[[], re.Pattern[str]],
    probe_local_models: Callable[[], dict[str, list[str]]],
):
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
                html = render_ui_html(ui_html_path())
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html)
                return

            if path.startswith("/static/"):
                raw_rel = path[len("/static/") :]
                decoded_rel = urllib.parse.unquote(raw_rel)
                parts = [p for p in decoded_rel.split("/") if p != ""]
                if (
                    decoded_rel
                    and "\\" not in decoded_rel
                    and not decoded_rel.startswith("/")
                    and parts
                    and all(p not in (".", "..") and safe_name_re().match(p) for p in parts)
                ):
                    static_root = UI_STATIC_DIR.resolve()
                    target = static_root.joinpath(*parts).resolve()
                    ctype = _STATIC_CONTENT_TYPES.get(target.suffix.lower())
                    if ctype and static_root in target.parents and target.is_file():
                        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "static asset not found"})
                return

            if path == "/api/glossary":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_limit = (qs.get("limit") or ["40"])[0]
                try:
                    limit_val = int(raw_limit)
                except ValueError:
                    limit_val = 40
                payload = search_glossary(
                    query=(qs.get("q") or [""])[0],
                    category=(qs.get("category") or [""])[0],
                    domain=(qs.get("domain") or [""])[0],
                    stage=(qs.get("stage") or [""])[0],
                    limit=limit_val,
                )
                self._send_json(HTTPStatus.OK, payload)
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

            if path == "/api/modeling/providers":
                self._send_json(HTTPStatus.OK, {"providers": manager.list_modeling_providers()})
                return

            if path == "/api/credentials":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "credentials": manager.get_credentials_summary(),
                        "providers": manager.list_modeling_providers(),
                    },
                )
                return

            if path == "/api/skills":
                self._send_json(HTTPStatus.OK, {"skills": manager.list_skill_nodes()})
                return

            if path.startswith("/api/skills/"):
                skill_id = urllib.parse.unquote(path[len("/api/skills/") :]).strip()
                if not skill_id or "/" in skill_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid skill_id"})
                    return
                try:
                    self._send_json(HTTPStatus.OK, manager.read_skill_node(skill_id))
                except (KeyError, ValueError) as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return

            if path == "/api/jobs":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_limit = (qs.get("limit") or ["20"])[0]
                try:
                    lim = max(1, min(int(raw_limit), 50))
                except ValueError:
                    lim = 20
                self._send_json(
                    HTTPStatus.OK,
                    manager.get_job_status(
                        job_id=(qs.get("job_id") or [""])[0] or None,
                        kind=(qs.get("kind") or [""])[0] or None,
                        status=(qs.get("status") or [""])[0] or None,
                        limit=lim,
                    ),
                )
                return

            if path == "/api/mcp/activity":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_limit = (qs.get("limit") or ["30"])[0]
                try:
                    lim = max(1, min(int(raw_limit), 100))
                except ValueError:
                    lim = 30
                self._send_json(
                    HTTPStatus.OK,
                    manager.list_mcp_activity(
                        limit=lim,
                        tool_name=(qs.get("tool_name") or [""])[0] or None,
                        status=(qs.get("status") or [""])[0] or None,
                    ),
                )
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
                if len(parts) == 2 and all(safe_name_re().match(p) for p in parts):
                    target = (manager.workspace_dir / "renders" / parts[0] / parts[1]).resolve()
                    renders_root = (manager.workspace_dir / "renders").resolve()
                    if renders_root in target.parents and target.is_file():
                        ctype = "image/png" if target.suffix.lower() == ".png" else "application/json; charset=utf-8"
                        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "render file not found"})
                return

            if path.startswith("/api/workspace/media/"):
                parts = path[len("/api/workspace/media/") :].split("/")
                if len(parts) == 3 and parts[0] in ("turnarounds", "modeling") and all(safe_name_re().match(p) for p in parts):
                    bucket_root = (manager.workspace_dir / parts[0]).resolve()
                    target = (bucket_root / parts[1] / parts[2]).resolve()
                    media_types = {
                        ".png": "image/png",
                        ".jpg": "image/jpeg",
                        ".jpeg": "image/jpeg",
                        ".webp": "image/webp",
                        ".json": "application/json; charset=utf-8",
                    }
                    ctype = media_types.get(target.suffix.lower())
                    if ctype and bucket_root in target.parents and target.is_file():
                        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace media file not found"})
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

                if path == "/api/stages":
                    self._send_json(HTTPStatus.CREATED, manager.create_stage(body))
                    return

                if path == "/api/workflow/preset":
                    self._send_json(HTTPStatus.OK, manager.apply_workflow_preset(str(body.get("preset", ""))))
                    return

                if path == "/api/turnaround/prompt":
                    self._send_json(
                        HTTPStatus.OK,
                        build_turnaround_prompt(
                            brief=str(body.get("brief", "")),
                            pose_preset=str(body.get("pose_preset", "apose_40")),
                            style_notes=str(body.get("style_notes", "")),
                            glossary_terms=body.get("glossary_terms") if isinstance(body.get("glossary_terms"), list) else None,
                            part_names=body.get("part_names") if isinstance(body.get("part_names"), list) else None,
                        ),
                    )
                    return

                if path == "/api/turnaround/ingest":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.register_turnaround(
                            stage_id=body.get("stage_id"),
                            image_path=str(body.get("image_path", "")),
                            image_data_url=str(body.get("image_data_url", "")),
                            breakdown_path=str(body.get("breakdown_path", "")),
                            part_names=body.get("part_names") if isinstance(body.get("part_names"), list) else None,
                            brief=str(body.get("brief", "")),
                            pose_preset=str(body.get("pose_preset", "apose_40")),
                            prompt_used=str(body.get("prompt", "")),
                            source_kind=str(body.get("source_kind", "upload")),
                        ),
                    )
                    return

                if path == "/api/turnaround/generate":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.start_turnaround_generation(
                            stage_id=body.get("stage_id"),
                            brief=str(body.get("brief", "")),
                            pose_preset=str(body.get("pose_preset", "apose_40")),
                            style_notes=str(body.get("style_notes", "")),
                            glossary_terms=body.get("glossary_terms") if isinstance(body.get("glossary_terms"), list) else None,
                            part_names=body.get("part_names") if isinstance(body.get("part_names"), list) else None,
                            channel=str(body.get("channel", "agent")),
                            mode=str(body.get("mode", "dry_run")),
                            base_url=str(body.get("base_url", "")),
                            model=str(body.get("model", "gpt-image-1")),
                            size=str(body.get("size", "1536x1024")),
                            api_key_env=str(body.get("api_key_env", "HELLO_3DNEKO_IMAGE_API_KEY")),
                        ),
                    )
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
                    self._send_json(HTTPStatus.OK, {"probed": probe_local_models(), "state": manager.snapshot_state()})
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

                if path == "/api/mcp/hold":
                    self._send_json(HTTPStatus.OK, manager.set_mcp_dispatch_hold(bool(body.get("hold", False))))
                    return

                if path == "/api/graph/layout":
                    self._send_json(HTTPStatus.OK, manager.save_graph_layout(body if isinstance(body, dict) else {}))
                    return

                if path == "/api/circuit-breaker/reset":
                    self._send_json(HTTPStatus.OK, manager.reset_circuit_breaker())
                    return

                if path == "/api/credentials":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.save_provider_credentials(
                            provider=str(body.get("provider", "")),
                            values=body.get("values") if isinstance(body.get("values"), dict) else None,
                            clear=bool(body.get("clear", False)),
                        ),
                    )
                    return

                if path == "/api/skills/dispatch":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.dispatch_skill_repair(
                            skill_id=str(body.get("skill_id", "")),
                            stage_id=body.get("stage_id"),
                            agent_id=body.get("agent_id"),
                            asset_path=str(body.get("asset_path", "")),
                            instruction=str(body.get("instruction", "")),
                            mode=str(body.get("mode", "dry_run")),
                        ),
                    )
                    return

                if path == "/api/modeling/generate":
                    self._send_json(
                        HTTPStatus.OK,
                        manager.start_modeling_job(
                            stage_id=body.get("stage_id"),
                            provider=str(body.get("provider", "rodin_cli")),
                            action=str(body.get("action", "generate")),
                            images=body.get("images") if isinstance(body.get("images"), list) else None,
                            prompt=str(body.get("prompt", "")),
                            tier=str(body.get("tier", "Gen-2.5-High")),
                            mesh_mode=str(body.get("mesh_mode", "Raw")),
                            source_external_id=str(body.get("source_external_id", "")),
                            submit_url=str(body.get("submit_url", "")),
                            poll_url_template=str(body.get("poll_url_template", "")),
                            api_key_env=str(body.get("api_key_env", "HELLO_3DNEKO_3D_API_KEY")),
                            dry_run=bool(body.get("dry_run", True)),
                            sync=bool(body.get("sync", False)),
                        ),
                    )
                    return

                if path.startswith("/api/modeling/jobs/") and path.endswith("/resume"):
                    job_id = path[len("/api/modeling/jobs/") : -len("/resume")]
                    self._send_json(
                        HTTPStatus.OK,
                        manager.resume_modeling_job(job_id, sync=bool(body.get("sync", False))),
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except StageEditError as exc:
                status = HTTPStatus.NOT_FOUND if str(exc) == "stageNotFound" else HTTPStatus.BAD_REQUEST
                self._send_json(status, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_PATCH(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                if path.startswith("/api/stages/"):
                    stage_id = urllib.parse.unquote(path.removeprefix("/api/stages/"))
                    self._send_json(HTTPStatus.OK, manager.update_stage(stage_id, body))
                    return
                if path.startswith("/api/tickets/"):
                    parts = path[len("/api/tickets/") :].split("/")
                    if len(parts) == 2:
                        self._send_json(HTTPStatus.OK, manager.update_ticket(parts[0], parts[1], body))
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except StageEditError as exc:
                status = HTTPStatus.NOT_FOUND if str(exc) == "stageNotFound" else HTTPStatus.BAD_REQUEST
                self._send_json(status, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_DELETE(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                if path.startswith("/api/stages/"):
                    stage_id = urllib.parse.unquote(path.removeprefix("/api/stages/"))
                    self._send_json(HTTPStatus.OK, manager.delete_stage(stage_id))
                    return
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
            except StageEditError as exc:
                status = HTTPStatus.NOT_FOUND if str(exc) == "stageNotFound" else HTTPStatus.CONFLICT
                self._send_json(status, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return StudioHandler
