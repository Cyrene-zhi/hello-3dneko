# SPDX-License-Identifier: Apache-2.0
"""Open BYOK AI 3D modeling provider adapters for Hello 3DNeko Studio.

Strictly zero-auto-retry, idempotent external_id persistence before polling,
and secret-redacted error reporting. Zero third-party dependencies beyond
the repo baseline (requests/stdlib) and zero bpy imports.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pipeline.config import DEFAULT_HYPER3D_CMD
from pipeline.guards import PaidCallGuardError, redact_secrets

MAX_MODEL_DOWNLOAD_BYTES = 256 * 1024 * 1024


@dataclass
class ModelingRequest:
    provider: str = "rodin_cli"  # "rodin_cli" | "generic_http"
    action: str = "generate"  # "generate" | "bang" | "rigging"
    images: list[Path] = field(default_factory=list)
    prompt: str = ""
    tier: str = "Gen-2.5-High"
    mesh_mode: str = "Raw"
    source_external_id: str = ""
    bang_strength: int = 12
    bang_instruction: str = ""
    # Optional generic HTTP BYOK endpoint overrides (never store raw tokens here)
    submit_url: str = ""
    poll_url_template: str = ""
    api_key_env: str = "HELLO_3DNEKO_3D_API_KEY"
    extra_params: dict[str, Any] = field(default_factory=dict)


class ModelingProvider(Protocol):
    id: str
    name: str

    def probe(self) -> dict[str, Any]: ...
    def submit(self, req: ModelingRequest) -> dict[str, Any]: ...
    def poll(self, external_id: str, req: ModelingRequest) -> dict[str, Any]: ...
    def download(self, external_id: str, out_dir: Path, req: ModelingRequest) -> dict[str, Any]: ...


def _exec_hyper3d(cmd_name: str, args: list[str], timeout: int = 120) -> dict[str, Any]:
    prefix = ["cmd", "/c", cmd_name] if os.name == "nt" else [cmd_name]
    cmd = prefix + ["--output", "json"] + args
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        detail = redact_secrets(f"{proc.stdout[:400]} {proc.stderr[:400]}".strip())
        raise PaidCallGuardError(f"hyper3d failed ({proc.returncode}): {detail}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise PaidCallGuardError(f"hyper3d returned non-JSON output: {exc}") from None
    if not isinstance(data, dict):
        raise PaidCallGuardError("hyper3d returned non-object JSON payload")
    return data


class RodinCliProvider:
    """Hyper3D Rodin CLI adapter reusing the repo's exact flag conventions."""

    id = "rodin_cli"
    name = "Hyper3D Rodin CLI (BYOK)"

    def __init__(self, hyper3d_cmd: str = DEFAULT_HYPER3D_CMD) -> None:
        self.hyper3d_cmd = hyper3d_cmd

    def probe(self) -> dict[str, Any]:
        found = shutil.which(self.hyper3d_cmd) or (self.hyper3d_cmd if Path(self.hyper3d_cmd).is_file() else "")
        return {
            "id": self.id,
            "name": self.name,
            "kind": "cli",
            "available": bool(found),
            "executable_label": Path(found).name if found else "not installed",
            "actions": ["generate", "bang", "rigging"],
            "description": "Local Hyper3D Rodin CLI (Gen-2.5 / BANG / Shell Rigging) with idempotent generation_id.",
        }

    def submit(self, req: ModelingRequest) -> dict[str, Any]:
        if req.action == "generate":
            if not req.images and not req.prompt.strip():
                raise ValueError("Rodin generate requires at least one image or a text prompt")
            args = [
                "generate",
                "--tier", req.tier,
                "--mesh-mode", req.mesh_mode,
                "--texture-delight",
                "--format", "glb",
            ]
            if req.prompt.strip():
                args.extend(["--prompt", req.prompt.strip()])
            for img in req.images:
                p = Path(img).resolve()
                if not p.is_file():
                    raise FileNotFoundError(f"Missing input image for 3D generation: {img}")
                args.extend(["--image", str(p)])
        elif req.action == "bang":
            if not req.source_external_id.strip():
                raise ValueError("Rodin 'bang' requires source_external_id from a completed generate job")
            args = ["bang", req.source_external_id.strip(), "--strength", str(req.bang_strength), "--format", "glb"]
            if req.bang_instruction.strip():
                args.extend(["--instruction", req.bang_instruction.strip()])
        elif req.action == "rigging":
            if not req.source_external_id.strip():
                raise ValueError("Rodin 'rigging' requires source_external_id from a completed generate job")
            args = [
                "rigging",
                req.source_external_id.strip(),
                "--bone-template", "human",
                "--skinning-method", "shell",
                "--format", "glb",
            ]
        else:
            raise ValueError(f"Unsupported Rodin action: {req.action}")

        resp = _exec_hyper3d(self.hyper3d_cmd, args, timeout=120)
        gid = str(resp.get("generation_id") or resp.get("id") or "").strip()
        if not gid:
            raise PaidCallGuardError("Rodin submit response did not include generation_id")
        return {"external_id": gid, "status": str(resp.get("status") or "queued")}

    def poll(self, external_id: str, req: ModelingRequest) -> dict[str, Any]:
        del req
        resp = _exec_hyper3d(self.hyper3d_cmd, ["poll", external_id, "--timeout", "20"], timeout=45)
        raw_status = str(resp.get("status") or "running").lower()
        if raw_status in ("completed", "succeeded", "done"):
            return {"status": "completed", "phase": "ready_to_download", "percent": 90, "detail": "Remote 3D mesh ready"}
        if raw_status in ("failed", "error", "cancelled"):
            return {"status": "failed", "phase": raw_status, "percent": 0, "detail": str(resp.get("message") or raw_status)}
        pct = resp.get("progress")
        pct_val = int(pct) if isinstance(pct, (int, float)) and 0 <= pct <= 100 else 45
        return {"status": "running", "phase": raw_status, "percent": pct_val, "detail": f"Rodin {raw_status}"}

    def download(self, external_id: str, out_dir: Path, req: ModelingRequest) -> dict[str, Any]:
        del req
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        res = _exec_hyper3d(self.hyper3d_cmd, ["result", external_id], timeout=60)
        files_out: list[dict[str, Any]] = []
        primary_asset = ""
        for item in res.get("files") or []:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            fname = Path(str(item.get("name") or "model.glb")).name
            dst = out_dir / fname
            with urllib.request.urlopen(str(item["url"]), timeout=120) as dl:
                blob = dl.read(MAX_MODEL_DOWNLOAD_BYTES + 1)
                if len(blob) > MAX_MODEL_DOWNLOAD_BYTES:
                    raise PaidCallGuardError(f"Downloaded asset '{fname}' exceeds size limit")
            dst.write_bytes(blob)
            rec = {"name": fname, "path": str(dst), "bytes": dst.stat().st_size}
            files_out.append(rec)
            if not primary_asset and fname.lower().endswith((".glb", ".gltf", ".blend")):
                primary_asset = str(dst)
        return {"files": files_out, "primary_asset": primary_asset}


class GenericHttp3DProvider:
    """Open BYOK HTTP adapter for Meshy/Tripo/self-hosted Hunyuan3D/Trellis services."""

    id = "generic_http"
    name = "Open HTTP 3D API (Meshy / Tripo / Local)"

    def probe(self) -> dict[str, Any]:
        submit_url = os.environ.get("HELLO_3DNEKO_3D_SUBMIT_URL", "").strip()
        poll_tpl = os.environ.get("HELLO_3DNEKO_3D_POLL_URL", "").strip()
        key_set = bool(os.environ.get("HELLO_3DNEKO_3D_API_KEY", "").strip())
        return {
            "id": self.id,
            "name": self.name,
            "kind": "http",
            "available": bool(submit_url),
            "executable_label": "configured" if submit_url else "env not set",
            "actions": ["generate"],
            "key_configured": key_set,
            "poll_configured": bool(poll_tpl),
            "description": (
                "Generic JSON HTTP adapter. Set HELLO_3DNEKO_3D_SUBMIT_URL, "
                "HELLO_3DNEKO_3D_POLL_URL (with {id}), and HELLO_3DNEKO_3D_API_KEY."
            ),
        }

    def _headers(self, req: ModelingRequest) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key_env = req.api_key_env.strip() or "HELLO_3DNEKO_3D_API_KEY"
        token = os.environ.get(key_env, "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def submit(self, req: ModelingRequest) -> dict[str, Any]:
        url = req.submit_url.strip() or os.environ.get("HELLO_3DNEKO_3D_SUBMIT_URL", "").strip()
        if not url:
            raise ValueError("Missing submit_url or HELLO_3DNEKO_3D_SUBMIT_URL for generic_http provider")
        encoded_images: list[str] = []
        for img in req.images:
            p = Path(img).resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Missing input image: {img}")
            encoded_images.append("data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii"))
        payload = {
            "action": req.action,
            "prompt": req.prompt,
            "images": encoded_images,
            "format": "glb",
            **req.extra_params,
        }
        http_req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers=self._headers(req),
        )
        try:
            with urllib.request.urlopen(http_req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise PaidCallGuardError(redact_secrets(f"3D HTTP submit failed (zero auto-retry): {exc}")) from None
        ext_id = str(data.get("id") or data.get("task_id") or data.get("generation_id") or "").strip()
        if not ext_id:
            raise PaidCallGuardError("3D HTTP submit response missing id/task_id/generation_id")
        return {"external_id": ext_id, "status": str(data.get("status") or "queued")}

    def poll(self, external_id: str, req: ModelingRequest) -> dict[str, Any]:
        tpl = req.poll_url_template.strip() or os.environ.get("HELLO_3DNEKO_3D_POLL_URL", "").strip()
        if not tpl:
            raise ValueError("Missing poll_url_template or HELLO_3DNEKO_3D_POLL_URL")
        url = tpl.replace("{id}", external_id)
        http_req = urllib.request.Request(url, method="GET", headers=self._headers(req))
        try:
            with urllib.request.urlopen(http_req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise PaidCallGuardError(redact_secrets(f"3D HTTP poll failed: {exc}")) from None

        raw_status = str(data.get("status") or "running").lower()
        pct = data.get("progress")
        pct_val = int(pct) if isinstance(pct, (int, float)) and 0 <= pct <= 100 else 50
        if raw_status in ("completed", "succeeded", "done"):
            return {
                "status": "completed",
                "phase": "ready_to_download",
                "percent": 92,
                "detail": "Remote 3D asset ready",
                "download_url": str(data.get("glb_url") or data.get("model_url") or data.get("download_url") or ""),
            }
        if raw_status in ("failed", "error", "cancelled"):
            return {"status": "failed", "phase": raw_status, "percent": 0, "detail": str(data.get("error") or raw_status)}
        return {"status": "running", "phase": raw_status, "percent": pct_val, "detail": str(data.get("detail") or raw_status)}

    def download(self, external_id: str, out_dir: Path, req: ModelingRequest) -> dict[str, Any]:
        polled = self.poll(external_id, req)
        dl_url = str(polled.get("download_url") or "").strip()
        if not dl_url:
            raise PaidCallGuardError("3D HTTP poll response did not provide glb_url/model_url/download_url")
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dst = out_dir / f"{external_id}.glb"
        with urllib.request.urlopen(dl_url, timeout=120) as resp:
            blob = resp.read(MAX_MODEL_DOWNLOAD_BYTES + 1)
            if len(blob) > MAX_MODEL_DOWNLOAD_BYTES:
                raise PaidCallGuardError("Downloaded 3D asset exceeds size limit")
        dst.write_bytes(blob)
        return {
            "files": [{"name": dst.name, "path": str(dst), "bytes": dst.stat().st_size}],
            "primary_asset": str(dst),
        }


def get_modeling_provider(provider_id: str, *, hyper3d_cmd: str = DEFAULT_HYPER3D_CMD) -> ModelingProvider:
    pid = str(provider_id or "rodin_cli").strip().lower()
    if pid == "rodin_cli":
        return RodinCliProvider(hyper3d_cmd=hyper3d_cmd)
    if pid == "generic_http":
        return GenericHttp3DProvider()
    raise ValueError(f"Unsupported 3D modeling provider: {provider_id}")


def probe_modeling_providers(*, hyper3d_cmd: str = DEFAULT_HYPER3D_CMD) -> list[dict[str, Any]]:
    return [
        RodinCliProvider(hyper3d_cmd=hyper3d_cmd).probe(),
        GenericHttp3DProvider().probe(),
    ]
