# SPDX-License-Identifier: Apache-2.0
"""Offline tests for Hello 3DNeko Studio 2D Turnaround Workbench & 5-stage workflow."""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from pipeline.image_tools import inspect_turnaround_sheet
from pipeline.studio_server import create_studio_server


def _req(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _make_synthetic_turnaround(path: Path | None = None) -> bytes:
    """Create a clean 960x384 #FFFFFF sheet with 3 horizontally separated aligned silhouettes."""
    im = Image.new("RGB", (960, 384), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    # Front, Side, Back aligned top=48, bottom=336
    for cx in (160, 480, 800):
        draw.ellipse((cx - 28, 48, cx + 28, 104), fill=(90, 80, 170))
        draw.rectangle((cx - 38, 104, cx + 38, 250), fill=(120, 110, 210))
        draw.rectangle((cx - 30, 250, cx - 6, 336), fill=(70, 65, 130))
        draw.rectangle((cx + 6, 250, cx + 30, 336), fill=(70, 65, 130))
    buf = BytesIO()
    im.save(buf, "PNG")
    raw = buf.getvalue()
    if path is not None:
        path.write_bytes(raw)
    return raw


class StudioTurnaroundTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "ws"
        self.server, self.manager = create_studio_server(host="127.0.0.1", port=0, workspace_dir=self.ws)
        self.port = self.server.server_port
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self._tmp.cleanup()

    def test_preflight_workflow_preset_upload_and_mcp_turnaround(self) -> None:
        sheet_path = Path(self._tmp.name) / "synth_turnaround.png"
        png_bytes = _make_synthetic_turnaround(sheet_path)

        # Direct preflight check
        pref = inspect_turnaround_sheet(sheet_path)
        self.assertTrue(pref["passed"], pref)
        self.assertEqual(pref["detected_views"], 3)
        self.assertGreaterEqual(pref["white_bg_ratio"], 0.5)
        self.assertEqual(pref["top_align_drift_px"], 0)

        # Switch to 5-stage lifecycle preset
        code, st5 = _req(f"{self.base_url}/api/workflow/preset", method="POST", body={"preset": "lifecycle_5"})
        self.assertEqual(code, 200)
        self.assertEqual(st5["workflow_preset"], "lifecycle_5")
        self.assertEqual(st5["active_stage"], "s0_2d")
        self.assertIn("s1_gen", st5["stages"])
        self.assertEqual(st5["stages"]["s0_2d"]["kind"], "concept_2d")

        # Prompt composer
        code, prompt_res = _req(
            f"{self.base_url}/api/turnaround/prompt",
            method="POST",
            body={
                "brief": "Starlight anime mage with layered cape",
                "pose_preset": "apose_40",
                "glossary_terms": ["Sheen", "Silhouette Detail"],
            },
        )
        self.assertEqual(code, 200)
        self.assertIn("40-degree open A-pose", prompt_res["prompt"])
        self.assertIn("Sheen", prompt_res["prompt"])

        # Browser base64 upload ingest -> slices 3 views + serves media safely
        data_url = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
        code, ingested = _req(
            f"{self.base_url}/api/turnaround/ingest",
            method="POST",
            body={"stage_id": "s0_2d", "image_data_url": data_url, "brief": "Mage"},
        )
        self.assertEqual(code, 200)
        bundle = ingested["bundle"]
        self.assertTrue(bundle["ready_for_3d"])
        self.assertEqual(len(bundle["views"]), 3)
        with urllib.request.urlopen(f"{self.base_url}{bundle['views'][0]['url']}", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.read().startswith(b"\x89PNG"))

        # Media path traversal blocked
        try:
            urllib.request.urlopen(f"{self.base_url}/api/workspace/media/turnarounds/..%2F/studio_state.json", timeout=5)
            self.fail("Expected 404 on traversal")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 404)
            exc.close()

        # BYOK OpenAI-compatible dry_run generation returns safe plan without external call
        code, gen_plan = _req(
            f"{self.base_url}/api/turnaround/generate",
            method="POST",
            body={
                "stage_id": "s0_2d",
                "brief": "Mecha lantern prop",
                "pose_preset": "prop_ortho",
                "channel": "openai_compat",
                "mode": "dry_run",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(gen_plan["plan"]["status"], "dry_run")

        # MCP studio_register_turnaround works end-to-end
        code, rpc = _req(
            f"{self.base_url}/mcp",
            method="POST",
            body={
                "jsonrpc": "2.0",
                "id": 301,
                "method": "tools/call",
                "params": {
                    "name": "studio_register_turnaround",
                    "arguments": {"stage_id": "s0_2d", "image_path": str(sheet_path), "brief": "MCP turnaround"},
                },
            },
        )
        self.assertEqual(code, 200)
        payload = json.loads(rpc["result"]["content"][0]["text"])
        self.assertTrue(payload["bundle"]["ready_for_3d"])


if __name__ == "__main__":
    unittest.main()
