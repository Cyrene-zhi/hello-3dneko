"""Unit & live headless-Blender tests for Hello 3DNeko Studio backend, BYOA agents, and MCP hub."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from pipeline.config import DEFAULT_BLENDER_EXE, require_blender
from pipeline.studio_server import _split_cli, create_studio_server


def _req(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


class StudioCliTests(unittest.TestCase):
    def test_split_cli_with_quoted_option_value(self) -> None:
        with patch("pipeline.studio_server.os.name", "posix"):
            args = _split_cli('"/opt/example cli/agent" --title="你好 Studio" {prompt}')
        self.assertEqual(args, ["/opt/example cli/agent", "--title=你好 Studio", "{prompt}"])

    def test_split_cli_preserves_windows_backslashes(self) -> None:
        with patch("pipeline.studio_server.os.name", "nt"):
            args = _split_cli(r'"tools\example cli\agent.exe" {prompt}')
        self.assertEqual(args, [r"tools\example cli\agent.exe", "{prompt}"])


class StudioServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.server, self.manager = create_studio_server(
            host="127.0.0.1",
            port=0,
            workspace_dir=Path(self._tmp.name),
        )
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self._tmp.cleanup()

    def test_state_custom_agent_tickets_and_mcp_rpc(self) -> None:
        code, state = _req(f"{self.base_url}/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(list(state["stages"].keys()), ["s1", "s2", "s3"])
        self.assertGreaterEqual(len(state["agents"]), 5)

        # Add & select custom CLI agent (using current Python interpreter)
        code, custom = _req(
            f"{self.base_url}/api/agents",
            method="POST",
            body={
                "name": "Echo Python Agent",
                "kind": "cli",
                "command": f'"{sys.executable}" -c "import sys; print(\'AGENT_OK:\' + sys.stdin.read().splitlines()[0])"',
                "desc": "Test custom CLI agent",
            },
        )
        self.assertEqual(code, 200)
        cid = custom["id"]

        # Create visual pin ticket
        code, ticket = _req(
            f"{self.base_url}/api/tickets",
            method="POST",
            body={"stage_id": "s1", "part": "Primary_Mesh", "pose": "back", "x": 45, "y": 72, "note": "Check normals"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(ticket["part"], "Primary_Mesh")

        # Live CLI dispatch against custom Python agent
        code, disp = _req(
            f"{self.base_url}/api/dispatch",
            method="POST",
            body={"stage_id": "s1", "agent_id": cid, "mode": "live", "instruction": "Verify stream"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(disp["job"]["status"], "running")

        # Real handshake ping against custom Python CLI agent & MCP bridge
        code, ping_cli = _req(
            f"{self.base_url}/api/agents/ping",
            method="POST",
            body={"agent_id": cid, "message": "你好"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(ping_cli["ok"])
        self.assertIn("AGENT_OK:你好", ping_cli["reply"])
        self.assertGreaterEqual(ping_cli["latency_ms"], 0.0)

        code, ping_mcp = _req(
            f"{self.base_url}/api/agents/ping",
            method="POST",
            body={"agent_id": "mcp_bridge"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(ping_mcp["ok"])

        # Model discovery probe + selection & bilingual language preference persistence
        code, probed = _req(f"{self.base_url}/api/models/probe", method="POST", body={})
        self.assertEqual(code, 200)
        self.assertIn("codex_cli", probed["probed"])

        code, pref = _req(
            f"{self.base_url}/api/preferences",
            method="POST",
            body={"lang": "en", "agent_id": "codex_cli", "model": "gpt-6.2-sol", "effort": "high"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(pref["lang"], "en")
        self.assertEqual(pref["active_models"]["codex_cli"], "gpt-6.2-sol")
        self.assertEqual(pref["active_efforts"]["codex_cli"], "high")

        # Onboarding gate MUST block until headless Blender probe also passes
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            _req(f"{self.base_url}/api/onboarding/complete", method="POST", body={})
        self.assertEqual(ctx.exception.code, 400)

        # MCP JSON-RPC 2.0 tools/list + studio_list_tickets + studio_submit_candidate
        code, tools_resp = _req(
            f"{self.base_url}/mcp",
            method="POST",
            body={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        self.assertEqual(code, 200)
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
        self.assertTrue({"studio_get_state", "studio_list_tickets", "studio_trigger_blender_preview", "studio_submit_candidate"} <= tool_names)

        code, call_resp = _req(
            f"{self.base_url}/mcp",
            method="POST",
            body={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "studio_submit_candidate", "arguments": {"stage_id": "s3", "candidate_name": "cand_v5.glb", "summary": "Fixed hem"}},
            },
        )
        self.assertEqual(code, 200)
        self.assertIn("cand_v5.glb", call_resp["result"]["content"][0]["text"])

    def test_headless_blender_probe_and_demo_render(self) -> None:
        try:
            require_blender(DEFAULT_BLENDER_EXE)
        except FileNotFoundError:
            self.skipTest("Blender executable not available on host")

        code, probe = _req(f"{self.base_url}/api/blender/probe", method="POST", body={})
        self.assertEqual(code, 200)
        self.assertTrue(probe["probed"])
        self.assertTrue(probe["version"])

        # After both Blender probe + MCP handshake pass, onboarding gate unlocks
        _req(f"{self.base_url}/api/agents/ping", method="POST", body={"agent_id": "mcp_bridge"})
        code, unlocked = _req(f"{self.base_url}/api/onboarding/complete", method="POST", body={})
        self.assertEqual(code, 200)
        self.assertTrue(unlocked["onboarding_completed"])

        code, render = _req(
            f"{self.base_url}/api/blender/render",
            method="POST",
            body={"stage_id": "s3", "res": 256, "samples": 4, "sync": True},
        )
        self.assertEqual(code, 200)
        self.assertGreater(render["summary"]["face_count"], 100)
        self.assertIn("front", render["urls"])

        with urllib.request.urlopen(f"{self.base_url}{render['urls']['front']}", timeout=15) as img_resp:
            png = img_resp.read()
            self.assertTrue(png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
