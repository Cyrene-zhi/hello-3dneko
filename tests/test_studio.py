"""Unit & live headless-Blender tests for Hello 3DNeko Studio backend, BYOA agents, and MCP hub."""

from __future__ import annotations

import inspect
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock, patch

from pipeline.config import DEFAULT_BLENDER_EXE, REPO_ROOT, require_blender
from pipeline.studio_mcp import process_mcp_line
from pipeline.studio_mcp_tools import inspect_retopo_progress
from pipeline.studio_server import StudioStateManager, _split_cli, create_studio_server

EXPECTED_MCP_TOOLS = frozenset(
    {
        "studio_get_state",
        "studio_list_tickets",
        "studio_add_log",
        "studio_trigger_blender_preview",
        "studio_submit_candidate",
        "studio_run_triage",
        "studio_start_retopo",
        "studio_get_job_status",
        "studio_cancel_job",
        "studio_switch_asset",
        "studio_create_ticket",
        "studio_update_ticket",
        "studio_pull_dispatch",
        "studio_search_glossary",
        "studio_list_mcp_activity",
        "studio_register_turnaround",
        "studio_start_3d_generation",
        "studio_list_skill_nodes",
        "studio_read_skill_node",
    }
)


def _req(url: str, method: str = "GET", body: dict | list | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _req_raw(url: str, method: str = "POST", raw_body: bytes | None = None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=raw_body, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read()
        finally:
            exc.close()


def _write_minimal_glb(path: Path) -> Path:
    """Write a minimal valid glTF 2.0 binary (.glb) containing a single closed tetrahedron."""
    positions = struct.pack(
        "<12f",
        0.0, 0.0, 0.0,
        1.0, 0.0, 0.0,
        0.5, 1.0, 0.0,
        0.5, 0.5, 1.0,
    )
    indices = struct.pack("<12H", 0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3)
    bin_chunk = positions + indices
    while len(bin_chunk) % 4:
        bin_chunk += b"\x00"

    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "TestTetra"}],
        "meshes": [
            {
                "name": "TestTetra",
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}],
            }
        ],
        "buffers": [{"byteLength": len(bin_chunk)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
            {"buffer": 0, "byteOffset": len(positions), "byteLength": len(indices), "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 4,
                "type": "VEC3",
                "min": [0.0, 0.0, 0.0],
                "max": [1.0, 1.0, 1.0],
            },
            {
                "bufferView": 1,
                "componentType": 5123,
                "count": 12,
                "type": "SCALAR",
                "min": [0],
                "max": [3],
            },
        ],
    }
    json_chunk = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_chunk) % 4:
        json_chunk += b" "

    total_length = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    glb = (
        struct.pack("<III", 0x46546C67, 2, total_length)
        + struct.pack("<II", len(json_chunk), 0x4E4F534A)
        + json_chunk
        + struct.pack("<II", len(bin_chunk), 0x004E4942)
        + bin_chunk
    )
    path.write_bytes(glb)
    return path


class StudioCliTests(unittest.TestCase):
    def test_split_cli_with_quoted_option_value(self) -> None:
        with mock.patch("pipeline.studio_server.os.name", "posix"):
            args = _split_cli('"/opt/example cli/agent" --title="你好 Studio" {prompt}')
        self.assertEqual(args, ["/opt/example cli/agent", "--title=你好 Studio", "{prompt}"])

    def test_split_cli_preserves_windows_backslashes(self) -> None:
        with mock.patch("pipeline.studio_server.os.name", "nt"):
            args = _split_cli(r'"tools\example cli\agent.exe" {prompt}')
        self.assertEqual(args, [r"tools\example cli\agent.exe", "{prompt}"])


class StudioServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._start_server()

    def _start_server(self) -> None:
        self.server, self.manager = create_studio_server(
            host="127.0.0.1",
            port=0,
            workspace_dir=Path(self._tmp.name),
        )
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def tearDown(self) -> None:
        self._stop_server()
        self._tmp.cleanup()

    def _stage_req(self, path: str, method: str = "GET", **body: object) -> tuple[int, dict]:
        return _req(self.base_url + path, method, body if method in {"POST", "PATCH"} else None)

    def _assert_stage_delete_error(self, sid: str, key: str) -> None:
        with self.assertRaises(urllib.error.HTTPError) as err:
            self._stage_req(f"/api/stages/{sid}", "DELETE")
        with err.exception as response:
            self.assertEqual(response.code, 409)
            self.assertEqual(json.load(response), {"error": key})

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

    def _mcp_rpc(self, payload: dict | list) -> tuple[int, dict]:
        return _req(f"{self.base_url}/mcp", method="POST", body=payload)

    def _mcp_call(self, name: str, arguments: dict | None = None, req_id: int = 1) -> dict:
        code, resp = self._mcp_rpc(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments if arguments is not None else {}},
            }
        )
        self.assertEqual(code, 200)
        self.assertNotIn("error", resp, msg=f"Unexpected MCP error for {name}: {resp}")
        return json.loads(resp["result"]["content"][0]["text"])

    def _mcp_call_error(self, name: str, arguments: object = None, req_id: int = 1) -> dict:
        code, resp = self._mcp_rpc(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments if arguments is not None else {}},
            }
        )
        self.assertEqual(code, 200)
        self.assertIn("error", resp, msg=f"Expected MCP error for {name}, got: {resp}")
        return resp["error"]

    def test_mcp_jsonrpc_protocol_and_stdio_bridge(self) -> None:
        # 1. initialize
        code, init_resp = self._mcp_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(code, 200)
        self.assertEqual(init_resp["jsonrpc"], "2.0")
        self.assertEqual(init_resp["id"], 1)
        self.assertEqual(init_resp["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "hello-3dneko-studio")
        self.assertEqual(init_resp["result"]["serverInfo"]["version"], "1.1.0")
        self.assertIn("tools", init_resp["result"]["capabilities"])

        # 2. ping (including explicit "id": null per JSON-RPC 2.0 — NOT a notification)
        code, ping_resp = self._mcp_rpc({"jsonrpc": "2.0", "id": "p1", "method": "ping", "params": {}})
        self.assertEqual(code, 200)
        self.assertEqual(ping_resp["id"], "p1")
        self.assertEqual(ping_resp["result"], {})

        code, null_id_ping = self._mcp_rpc({"jsonrpc": "2.0", "id": None, "method": "ping", "params": {}})
        self.assertEqual(code, 200)
        self.assertIsNone(null_id_ping["id"])
        self.assertEqual(null_id_ping["result"], {})

        # 3. notifications/initialized -> HTTP 204 No Content with empty body
        notif_bytes = json.dumps(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        ).encode("utf-8")
        status, body = _req_raw(f"{self.base_url}/mcp", method="POST", raw_body=notif_bytes)
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")

        # Other notification without id also yields 204 empty body
        cancel_notif = json.dumps(
            {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 9}}
        ).encode("utf-8")
        status, body = _req_raw(f"{self.base_url}/mcp", method="POST", raw_body=cancel_notif)
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")

        # 4. tools/list -> verify all 13 tools present with Draft-07 inputSchema
        code, list_resp = self._mcp_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        self.assertEqual(code, 200)
        tools = list_resp["result"]["tools"]
        tool_names = {t["name"] for t in tools}
        self.assertEqual(len(tools), len(EXPECTED_MCP_TOOLS))
        self.assertEqual(tool_names, EXPECTED_MCP_TOOLS)
        for spec in tools:
            self.assertTrue(spec.get("description"))
            self.assertEqual(spec["inputSchema"]["type"], "object")
        add_log_spec = next(spec for spec in tools if spec["name"] == "studio_add_log")
        self.assertEqual(add_log_spec["inputSchema"]["properties"]["tag"]["default"], "MCP-AGENT")

        # 5. HTTP malformed JSON -> -32700
        status, raw_err = _req_raw(f"{self.base_url}/mcp", method="POST", raw_body=b"{bad")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(raw_err.decode("utf-8"))["error"]["code"], -32700)

        # 6. -32600 Invalid Request (missing jsonrpc / wrong version / non-object body)
        code, missing_ver = self._mcp_rpc({"id": 10, "method": "ping"})
        self.assertEqual(code, 200)
        self.assertEqual(missing_ver["error"]["code"], -32600)

        code, bad_ver = self._mcp_rpc({"jsonrpc": "1.0", "id": 11, "method": "ping"})
        self.assertEqual(code, 200)
        self.assertEqual(bad_ver["error"]["code"], -32600)

        code, non_obj = self._mcp_rpc([1, 2, 3])
        self.assertEqual(code, 200)
        self.assertEqual(non_obj["error"]["code"], -32600)

        # 7. -32601 Method not found & Unknown tool
        code, bad_method = self._mcp_rpc({"jsonrpc": "2.0", "id": 12, "method": "resources/unknown", "params": {}})
        self.assertEqual(code, 200)
        self.assertEqual(bad_method["error"]["code"], -32601)

        err_tool = self._mcp_call_error("studio_nonexistent_tool", {}, req_id=13)
        self.assertEqual(err_tool["code"], -32601)

        # 8. -32602 Invalid params (missing required arg, invalid enum, unknown stage_id, non-dict arguments)
        self.assertEqual(self._mcp_call_error("studio_add_log", {}, req_id=14)["code"], -32602)
        self.assertEqual(self._mcp_call_error("studio_create_ticket", {}, req_id=15)["code"], -32602)
        self.assertEqual(
            self._mcp_call_error("studio_list_tickets", {"status": "bogus_status"}, req_id=16)["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error("studio_list_tickets", {"stage_id": "s99"}, req_id=17)["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error("studio_list_tickets", ["not", "a", "dict"], req_id=18)["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error("studio_trigger_blender_preview", {"res": 100}, req_id=180)["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error("studio_trigger_blender_preview", {"samples": 100}, req_id=181)["code"],
            -32602,
        )
        # FIX-09: unknown parameter keys rejected per additionalProperties: False
        unknown_key_err = self._mcp_call_error("studio_list_tickets", {"bogus_key": 1}, req_id=182)
        self.assertEqual(unknown_key_err["code"], -32602)
        self.assertIn("bogus_key", unknown_key_err["message"])
        self.assertEqual(
            self._mcp_call_error("studio_get_state", {"unexpected": True}, req_id=183)["code"],
            -32602,
        )

        # FIX-08: studio_add_log default tag is backward-compatible "MCP-AGENT", explicit tag still works
        default_log = self._mcp_call("studio_add_log", {"message": "hi"}, req_id=189)
        self.assertEqual(default_log["tag"], "MCP-AGENT")
        self.assertEqual(default_log["msg"], "hi")

        log_entry = self._mcp_call("studio_add_log", {"message": "MCP QA online", "tag": "QA"}, req_id=19)
        self.assertEqual(log_entry["tag"], "QA")
        self.assertEqual(log_entry["msg"], "MCP QA online")

        # 9. Real subprocess Stdio bridge E2E (5 input lines -> exactly 4 output lines)
        stdin_lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}}),
            "{bad",
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "studio_get_state", "arguments": {}},
                }
            ),
        ]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "run_pipeline.py"),
                "studio-mcp",
                "--studio-url",
                self.base_url,
            ],
            input="\n".join(stdin_lines) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"studio-mcp stderr: {proc.stderr}")
        out_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(out_lines), 4, msg=f"Expected 4 stdout lines, got {len(out_lines)}: {out_lines}")

        r_init, r_ping, r_bad, r_state = [json.loads(ln) for ln in out_lines]
        self.assertEqual(r_init["id"], 1)
        self.assertEqual(r_init["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(r_init["result"]["serverInfo"]["name"], "hello-3dneko-studio")

        self.assertEqual(r_ping["id"], 2)
        self.assertEqual(r_ping["result"], {})

        self.assertIsNone(r_bad["id"])
        self.assertEqual(r_bad["error"]["code"], -32700)

        self.assertEqual(r_state["id"], 3)
        state_payload = json.loads(r_state["result"]["content"][0]["text"])
        self.assertEqual(state_payload["active_stage"], "s1")
        self.assertEqual(list(state_payload["stages"].keys()), ["s1", "s2", "s3"])

        # Direct pure-function edge cases on process_mcp_line (FIX-02 strict JSON-RPC 2.0)
        endpoint = f"{self.base_url}/mcp"
        self.assertIsNone(process_mcp_line("   \n", endpoint))
        non_dict_resp = process_mcp_line("[1, 2]", endpoint)
        assert non_dict_resp is not None
        self.assertEqual(non_dict_resp["error"]["code"], -32600)

        empty_obj_resp = process_mcp_line("{}", endpoint)
        assert empty_obj_resp is not None
        self.assertEqual(empty_obj_resp["error"]["code"], -32600)

        bad_ver_resp = process_mcp_line('{"jsonrpc":"1.0","method":"ping"}', endpoint)
        assert bad_ver_resp is not None
        self.assertEqual(bad_ver_resp["error"]["code"], -32600)

        self.assertIsNone(process_mcp_line('{"jsonrpc":"2.0","method":"notifications/initialized"}', endpoint))

        null_id_stdio = process_mcp_line('{"jsonrpc":"2.0","id":null,"method":"ping"}', endpoint)
        self.assertEqual(null_id_stdio, {"jsonrpc": "2.0", "id": None, "result": {}})

        falsy_id_resp = process_mcp_line(
            json.dumps({"jsonrpc": "2.0", "id": 0, "method": "ping", "params": {}}),
            endpoint,
        )
        assert falsy_id_resp is not None
        self.assertEqual(falsy_id_resp["id"], 0)
        self.assertEqual(falsy_id_resp["result"], {})

    def test_mcp_ticket_lifecycle_and_dispatch_queue(self) -> None:
        # 1. Create ticket via MCP -> defaults status="open", author="mcp_agent"
        tk = self._mcp_call(
            "studio_create_ticket",
            {
                "stage_id": "s1",
                "part": "Outer_Robe",
                "pose": "back",
                "yaw": 180,
                "pitch": 10,
                "x": 45,
                "y": 72,
                "note": "Hem normals inverted near rear pleat",
            },
            req_id=1,
        )
        tid = tk["id"]
        self.assertEqual(tk["status"], "open")
        self.assertEqual(tk["author"], "mcp_agent")
        self.assertEqual(tk["resolution"], "")
        self.assertTrue(tk["checked"])
        self.assertTrue(tk["created_at"])
        self.assertTrue(tk["updated_at"])

        # Create a second ticket on s2 to verify stage filtering & stage_id auto-lookup
        tk_s2 = self._mcp_call(
            "studio_create_ticket",
            {"stage_id": "s2", "part": "Ribbon", "note": "Check silhouette thickness"},
            req_id=2,
        )
        tid_s2 = tk_s2["id"]

        # 2. POST /api/dispatch (mcp_bridge) pushes task pack into mcp_queue
        code, disp = _req(
            f"{self.base_url}/api/dispatch",
            method="POST",
            body={"stage_id": "s1", "agent_id": "mcp_bridge", "instruction": "Repair hem normals"},
        )
        self.assertEqual(code, 200)
        dispatch_job = disp["job"]
        dispatch_job_id = dispatch_job["id"]
        self.assertEqual(dispatch_job["status"], "waiting_mcp_consumer")
        # FIX-11: dispatch_to_agent adheres to unified Job Schema
        for required_key in ("input_path", "work_dir", "progress", "result", "error", "log_tail"):
            self.assertIn(required_key, dispatch_job)
        self.assertEqual(dispatch_job["progress"]["phase"], "waiting_mcp_consumer")
        self.assertIsNone(dispatch_job["result"])
        self.assertIsNone(dispatch_job["error"])
        self.assertIsInstance(dispatch_job["log_tail"], list)

        # 3. studio_pull_dispatch(ack=False) peeks without dequeuing
        other_stage_peek = self._mcp_call("studio_pull_dispatch", {"stage_id": "s2", "ack": False}, req_id=3)
        self.assertEqual(other_stage_peek["count"], 0)
        self.assertEqual(other_stage_peek["remaining"], 1)

        peek = self._mcp_call("studio_pull_dispatch", {"ack": False}, req_id=4)
        self.assertFalse(peek["acked"])
        self.assertEqual(peek["count"], 1)
        self.assertEqual(peek["remaining"], 1)
        self.assertEqual(peek["items"][0]["job_id"], dispatch_job_id)
        self.assertEqual(len(peek["items"][0]["payload"]["visual_tickets"]), 1)
        self.assertEqual(peek["items"][0]["payload"]["visual_tickets"][0]["id"], tid)

        # 4. studio_pull_dispatch(ack=True) claims & removes from queue, updating job status to "claimed"
        claimed = self._mcp_call("studio_pull_dispatch", {"job_id": dispatch_job_id, "ack": True}, req_id=5)
        self.assertTrue(claimed["acked"])
        self.assertEqual(claimed["count"], 1)
        self.assertEqual(claimed["remaining"], 0)
        self.assertEqual(claimed["items"][0]["job_id"], dispatch_job_id)

        job_info = self._mcp_call("studio_get_job_status", {"job_id": dispatch_job_id}, req_id=6)
        self.assertEqual(job_info["job"]["status"], "claimed")
        self.assertEqual(job_info["job"]["progress"]["phase"], "claimed")
        self.assertTrue(job_info["job"].get("claimed_at"))

        # Verify manual_pack dispatch also emits unified Job Schema
        code, manual_disp = _req(
            f"{self.base_url}/api/dispatch",
            method="POST",
            body={"stage_id": "s1", "agent_id": "manual_pack", "instruction": "Manual check"},
        )
        self.assertEqual(code, 200)
        for required_key in ("input_path", "work_dir", "progress", "result", "error", "log_tail"):
            self.assertIn(required_key, manual_disp["job"])
        self.assertEqual(manual_disp["job"]["progress"]["phase"], "ready_for_copy")

        # Subsequent pull sees empty queue
        empty_pull = self._mcp_call("studio_pull_dispatch", {"ack": True}, req_id=7)
        self.assertEqual(empty_pull["count"], 0)
        self.assertEqual(empty_pull["remaining"], 0)

        # 5. Ticket lifecycle: open -> in_progress -> resolved (omitting stage_id to test auto-lookup)
        in_prog = self._mcp_call(
            "studio_update_ticket",
            {"ticket_id": tid, "status": "in_progress"},
            req_id=8,
        )
        self.assertEqual(in_prog["status"], "in_progress")
        self.assertTrue(in_prog["checked"])  # in_progress preserves checked

        resolved = self._mcp_call(
            "studio_update_ticket",
            {
                "ticket_id": tid,
                "status": "resolved",
                "resolution": "Fixed hem normals in iter_02",
            },
            req_id=9,
        )
        self.assertEqual(resolved["status"], "resolved")
        self.assertEqual(resolved["resolution"], "Fixed hem normals in iter_02")
        self.assertFalse(resolved["checked"])  # auto-unchecked on resolved

        # Also test auto-lookup on non-active stage s2 + reopen auto-recheck rule
        wont_fix_s2 = self._mcp_call(
            "studio_update_ticket",
            {"ticket_id": tid_s2, "status": "wont_fix", "resolution": "Within tolerance"},
            req_id=10,
        )
        self.assertEqual(wont_fix_s2["status"], "wont_fix")
        self.assertFalse(wont_fix_s2["checked"])

        reopened_s2 = self._mcp_call(
            "studio_update_ticket",
            {"ticket_id": tid_s2, "status": "open"},
            req_id=11,
        )
        self.assertEqual(reopened_s2["status"], "open")
        self.assertTrue(reopened_s2["checked"])

        # Validation errors on update_ticket: empty patch & unknown ticket_id -> -32602
        self.assertEqual(self._mcp_call_error("studio_update_ticket", {"ticket_id": tid}, req_id=12)["code"], -32602)
        self.assertEqual(
            self._mcp_call_error(
                "studio_update_ticket", {"ticket_id": "S1-999-missing", "status": "resolved"}, req_id=13
            )["code"],
            -32602,
        )

        # 6. studio_list_tickets filtering by status
        tk_open_s1 = self._mcp_call(
            "studio_create_ticket",
            {"stage_id": "s1", "part": "Sleeve", "note": "Minor crease"},
            req_id=14,
        )
        resolved_list = self._mcp_call("studio_list_tickets", {"stage_id": "s1", "status": "resolved"}, req_id=15)
        self.assertEqual([t["id"] for t in resolved_list["tickets"]], [tid])
        self.assertEqual(resolved_list["tickets"][0]["resolution"], "Fixed hem normals in iter_02")

        open_list = self._mcp_call("studio_list_tickets", {"stage_id": "s1", "status": "open"}, req_id=16)
        self.assertEqual([t["id"] for t in open_list["tickets"]], [tk_open_s1["id"]])

        all_list = self._mcp_call("studio_list_tickets", {"stage_id": "s1"}, req_id=17)
        self.assertEqual({t["id"] for t in all_list["tickets"]}, {tid, tk_open_s1["id"]})

        # REST PATCH /api/tickets/{stage_id}/{ticket_id} also supports status + resolution
        code, patched = _req(
            f"{self.base_url}/api/tickets/s1/{tk_open_s1['id']}",
            method="PATCH",
            body={"status": "in_progress", "resolution": "Working via REST"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(patched["status"], "in_progress")
        self.assertEqual(patched["resolution"], "Working via REST")

        # Verify served UI & modular scripts contain ticket status badges & escHtml escaping across tickets, logs, snapshots, and pins
        with urllib.request.urlopen(f"{self.base_url}/", timeout=15) as ui_resp:
            html = ui_resp.read().decode("utf-8")
            self.assertEqual(ui_resp.status, 200)
            self.assertIn("/static/js/main.js", html)
            self.assertIn('id="panel-nodegraph"', html)
            self.assertIn('id="rpanel-dispatch"', html)

        def _fetch_text(rel_url: str) -> str:
            with urllib.request.urlopen(f"{self.base_url}{rel_url}", timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                return resp.read().decode("utf-8")

        i18n_js = _fetch_text("/static/js/core/i18n.js")
        store_js = _fetch_text("/static/js/core/store.js")
        viewport_js = _fetch_text("/static/js/modules/viewport.js")
        right_rail_js = _fetch_text("/static/js/modules/right_rail.js")
        left_rail_js = _fetch_text("/static/js/modules/left_rail.js")
        self.assertIn("ticketStatuses", i18n_js)
        self.assertIn("ticketResolutionPrefix", i18n_js)
        self.assertIn("escHtml", store_js)
        self.assertIn('data-pinid="${escHtml(tk.id)}"', viewport_js)
        self.assertIn("escHtml(row.msg)", right_rail_js)
        self.assertIn("escHtml(row.tag)", right_rail_js)
        self.assertIn("escHtml(sn.name)", left_rail_js)
        self.assertIn("escHtml(sn.meta)", left_rail_js)

        # 7. Reload StudioStateManager from persisted studio_state.json -> all extended fields intact
        reloaded = StudioStateManager(workspace_dir=Path(self._tmp.name))
        reloaded_tickets = {t["id"]: t for t in reloaded.stages["s1"]["tickets"]}
        self.assertIn(tid, reloaded_tickets)
        self.assertEqual(reloaded_tickets[tid]["status"], "resolved")
        self.assertEqual(reloaded_tickets[tid]["resolution"], "Fixed hem normals in iter_02")
        self.assertEqual(reloaded_tickets[tid]["author"], "mcp_agent")
        self.assertFalse(reloaded_tickets[tid]["checked"])
        self.assertTrue(reloaded_tickets[tid]["updated_at"])

        # 8. Legacy studio_state.json without status/resolution/author/updated_at backfills cleanly
        with tempfile.TemporaryDirectory() as legacy_dir:
            legacy_root = Path(legacy_dir)
            legacy_state = {
                "active_stage": "s1",
                "stages": {
                    "s1": {
                        "status": "pending",
                        "status_text": "待处理",
                        "tickets": [
                            {
                                "id": "S1-1-leg",
                                "part": "Skirt",
                                "pose": "front",
                                "yaw": 0,
                                "pitch": 10,
                                "x": 50,
                                "y": 50,
                                "note": "Legacy ticket without lifecycle fields",
                                "checked": True,
                                "created_at": "2026-01-01T00:00:00+00:00",
                            }
                        ],
                    }
                },
            }
            (legacy_root / "studio_state.json").write_text(
                json.dumps(legacy_state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            legacy_mgr = StudioStateManager(workspace_dir=legacy_root)
            self.assertEqual(len(legacy_mgr.stages["s1"]["tickets"]), 1)
            backfilled = legacy_mgr.stages["s1"]["tickets"][0]
            self.assertEqual(backfilled["status"], "open")
            self.assertEqual(backfilled["resolution"], "")
            self.assertEqual(backfilled["author"], "user")
            self.assertEqual(backfilled["updated_at"], "2026-01-01T00:00:00+00:00")
            self.assertTrue(backfilled["checked"])
            self.assertIsNone(legacy_mgr.stages["s1"]["latest_triage"])

    def test_mcp_asset_switch_and_candidate_snapshots(self) -> None:
        assets_dir = Path(self._tmp.name) / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        v1 = _write_minimal_glb(assets_dir / "v1.glb")
        v2 = _write_minimal_glb(assets_dir / "v2.glb")
        bad_txt = assets_dir / "notes.txt"
        bad_txt.write_text("not a 3d asset", encoding="utf-8")

        # 1. Switch asset & activate s2
        sw = self._mcp_call(
            "studio_switch_asset",
            {"stage_id": "s2", "asset_path": str(v1), "activate": True},
            req_id=1,
        )
        self.assertEqual(sw["active_stage"], "s2")
        self.assertEqual(sw["stage_id"], "s2")
        self.assertEqual(sw["asset_path"], str(v1.resolve()))

        state = self._mcp_call("studio_get_state", {}, req_id=2)
        self.assertEqual(state["active_stage"], "s2")
        self.assertEqual(state["stages"]["s2"]["asset_path"], str(v1.resolve()))

        # 2. Invalid suffix .txt & nonexistent path -> -32602
        self.assertEqual(
            self._mcp_call_error("studio_switch_asset", {"stage_id": "s2", "asset_path": str(bad_txt)}, req_id=3)[
                "code"
            ],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error(
                "studio_switch_asset",
                {"stage_id": "s2", "asset_path": str(assets_dir / "missing.glb")},
                req_id=4,
            )["code"],
            -32602,
        )

        # 3. Register first snapshot v1, then submit candidate v2.glb -> active=True & asset_path switched to v2
        cand1 = self._mcp_call(
            "studio_submit_candidate",
            {"stage_id": "s2", "candidate_name": "v1.glb", "asset_path": str(v1), "summary": "Baseline import"},
            req_id=5,
        )
        snap1_id = cand1["snapshot"]["id"]
        self.assertTrue(cand1["ok"])
        self.assertTrue(cand1["snapshot"]["active"])

        cand2 = self._mcp_call(
            "studio_submit_candidate",
            {"stage_id": "s2", "candidate_name": "v2.glb", "asset_path": str(v2), "summary": "Retopo pass"},
            req_id=6,
        )
        snap2_id = cand2["snapshot"]["id"]
        self.assertTrue(cand2["ok"])
        self.assertTrue(cand2["snapshot"]["active"])
        self.assertEqual(cand2["snapshot"]["name"], "v2.glb")
        self.assertEqual(cand2["snapshot"]["asset_path"], str(v2.resolve()))
        self.assertEqual(cand2["asset_path"], str(v2.resolve()))

        # 4. Switch active stage to s1, then switch s2 snapshot pointer with activate=False
        self._mcp_call("studio_switch_asset", {"stage_id": "s1", "activate": True}, req_id=7)
        sw_snap = self._mcp_call(
            "studio_switch_asset",
            {"stage_id": "s2", "snapshot_id": snap1_id, "activate": False},
            req_id=8,
        )
        self.assertEqual(sw_snap["active_stage"], "s1")  # activate=False keeps active_stage unchanged
        self.assertEqual(sw_snap["stage_id"], "s2")
        self.assertEqual(sw_snap["active_snapshot"]["id"], snap1_id)
        self.assertTrue(sw_snap["active_snapshot"]["active"])
        self.assertEqual(sw_snap["asset_path"], str(v1.resolve()))

        # Verify snap2 is now inactive and unknown snapshot_id returns -32602
        state_after = self._mcp_call("studio_get_state", {}, req_id=9)
        snaps_by_id = {sn["id"]: sn for sn in state_after["stages"]["s2"]["snapshots"]}
        self.assertTrue(snaps_by_id[snap1_id]["active"])
        self.assertFalse(snaps_by_id[snap2_id]["active"])
        self.assertEqual(
            self._mcp_call_error(
                "studio_switch_asset", {"stage_id": "s2", "snapshot_id": "mcp_missing"}, req_id=10
            )["code"],
            -32602,
        )

        # Verify snapshots & asset_path survive persistence reload
        reloaded = StudioStateManager(workspace_dir=Path(self._tmp.name))
        self.assertEqual(len(reloaded.stages["s2"]["snapshots"]), 2)
        self.assertEqual(reloaded.stages["s2"]["asset_path"], str(v1.resolve()))

    def test_mcp_retopo_async_job_progress_and_cancel(self) -> None:
        fake_glb = _write_minimal_glb(Path(self._tmp.name) / "retopo_input.glb")

        # 1. Parameter boundary validation errors -> -32602
        self.assertEqual(
            self._mcp_call_error(
                "studio_start_retopo",
                {"stage_id": "s1", "input_path": str(fake_glb), "min_faces": 5000, "max_faces": 1000},
                req_id=1,
            )["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error(
                "studio_start_retopo",
                {"stage_id": "s1", "input_path": str(fake_glb), "max_iters": 99},
                req_id=2,
            )["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error(
                "studio_start_retopo",
                {"stage_id": "s1", "input_path": str(fake_glb), "pymeshlab_operation": "unsupported"},
                req_id=3,
            )["code"],
            -32602,
        )
        # FIX-10: one-sided face bounds validated against CLI defaults (2500 / 22000)
        self.assertEqual(
            self._mcp_call_error(
                "studio_start_retopo",
                {"stage_id": "s1", "input_path": str(fake_glb), "min_faces": 30000},
                req_id=31,
            )["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error(
                "studio_start_retopo",
                {"stage_id": "s1", "input_path": str(fake_glb), "max_faces": 1000},
                req_id=32,
            )["code"],
            -32602,
        )

        # 2. Real dry-run subprocess via studio_start_retopo + poll studio_get_job_status until completed
        started = self._mcp_call(
            "studio_start_retopo",
            {"stage_id": "s1", "input_path": str(fake_glb), "max_iters": 3, "dry_run": True},
            req_id=4,
        )
        dry_job_id = started["id"]
        self.assertTrue(dry_job_id.startswith("retopo_s1_"))
        self.assertEqual(started["kind"], "retopo")
        self.assertIn(str((Path(self._tmp.name) / "retopo").resolve()), str(Path(started["work_dir"]).resolve()))

        deadline = time.monotonic() + 15.0
        final_job: dict | None = None
        while time.monotonic() < deadline:
            polled = self._mcp_call("studio_get_job_status", {"job_id": dry_job_id}, req_id=5)
            final_job = polled["job"]
            if final_job["status"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.1)

        assert final_job is not None
        self.assertEqual(final_job["status"], "completed", msg=f"Dry-run retopo failed: {final_job}")
        self.assertIsInstance(final_job["result"], dict)
        self.assertEqual(final_job["result"]["status"], "dry_run")
        self.assertEqual(final_job["progress"]["phase"], "dry_run")

        # List jobs filtered by kind & status
        listed = self._mcp_call(
            "studio_get_job_status",
            {"kind": "retopo", "status": "completed", "limit": 10},
            req_id=6,
        )
        self.assertGreaterEqual(listed["count"], 1)
        self.assertIn(dry_job_id, [j["id"] for j in listed["jobs"]])

        # 2b. Failed retopo without failure_report.json (e.g. alpha-wrap blocked) keeps terminal phase on re-poll
        blocked_start = self._mcp_call(
            "studio_start_retopo",
            {
                "stage_id": "s1",
                "input_path": str(fake_glb),
                "max_iters": 1,
                "pymeshlab_operation": "alpha-wrap",
            },
            req_id=61,
        )
        blocked_id = blocked_start["id"]
        blocked_deadline = time.monotonic() + 15.0
        blocked_job: dict | None = None
        while time.monotonic() < blocked_deadline:
            blocked_job = self._mcp_call("studio_get_job_status", {"job_id": blocked_id}, req_id=62)["job"]
            if blocked_job["status"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.1)
        assert blocked_job is not None
        self.assertEqual(blocked_job["status"], "failed")
        self.assertEqual(blocked_job["progress"]["phase"], "blocked")
        # Re-polling must not revert progress.phase back to "initializing"
        repoll_blocked = self._mcp_call("studio_get_job_status", {"job_id": blocked_id}, req_id=63)["job"]
        self.assertEqual(repoll_blocked["progress"]["phase"], "blocked")

        # 3. Unit test inspect_retopo_progress across all phases + corrupt/partial JSON tolerance
        with tempfile.TemporaryDirectory() as prog_tmp:
            work_dir = Path(prog_tmp) / "retopo_progress_run"

            # Phase: queued (dir does not exist yet)
            p_queued = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_queued["phase"], "queued")
            self.assertEqual(p_queued["current_iter"], 0)
            self.assertEqual(p_queued["completed_iters"], 0)
            self.assertIsNone(p_queued["best_score"])

            # Phase: initializing (empty dir)
            work_dir.mkdir(parents=True, exist_ok=True)
            p_init = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_init["phase"], "initializing")

            # Phase: baseline_ready
            (work_dir / "01_baseline_detector.json").write_text(
                json.dumps(
                    {
                        "mesh_count": 2,
                        "total_faces_raw": 480000,
                        "asset_tags": ["multi_part", "thin_sheet"],
                    }
                ),
                encoding="utf-8",
            )
            p_base = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_base["phase"], "baseline_ready")
            self.assertEqual(p_base["baseline_summary"]["mesh_count"], 2)
            self.assertEqual(p_base["baseline_summary"]["total_faces_raw"], 480000)
            self.assertEqual(p_base["baseline_summary"]["asset_tags"], ["multi_part", "thin_sheet"])

            # Phase: running_iteration (repair_plan written, corrupt/partial validation_verdict tolerance)
            iter1_dir = work_dir / "attempts" / "iter_01_quadriflow_sharp_flow_refine_bake"
            iter1_dir.mkdir(parents=True, exist_ok=True)
            (iter1_dir / "repair_plan.json").write_text(
                json.dumps({"iteration": 1, "strategy_id": "quadriflow_sharp_flow_refine_bake"}),
                encoding="utf-8",
            )
            (iter1_dir / "toolkit_exec.json").write_text("{}", encoding="utf-8")
            (iter1_dir / "validation_verdict.json").write_text('{"score": 78.', encoding="utf-8")  # partial write

            p_partial = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_partial["phase"], "running_iteration")
            self.assertEqual(p_partial["current_iter"], 1)
            self.assertEqual(p_partial["completed_iters"], 0)
            self.assertEqual(p_partial["latest_strategy"], "quadriflow_sharp_flow_refine_bake")
            self.assertFalse(p_partial["attempts"][0]["validated"])
            self.assertEqual(p_partial["attempts"][0]["status"], "validating")

            # Complete validation_verdict.json
            (iter1_dir / "validation_verdict.json").write_text(
                json.dumps(
                    {
                        "passed": False,
                        "score": 81.25,
                        "blocking_failures": ["Pillar3 Manifold: welded_non_manifold_edges=2"],
                    }
                ),
                encoding="utf-8",
            )
            p_iter1 = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_iter1["phase"], "running_iteration")
            self.assertEqual(p_iter1["completed_iters"], 1)
            self.assertAlmostEqual(p_iter1["best_score"], 81.25)
            self.assertFalse(p_iter1["attempts"][0]["passed"])
            self.assertEqual(len(p_iter1["attempts"][0]["blocking_failures"]), 1)

            # Failure report check before delivery_scorecard
            fail_path = work_dir / "failure_report.json"
            fail_path.write_text(
                json.dumps(
                    {
                        "status": "needs_human_review",
                        "outcome_kind": "PARTIAL_PROGRESS",
                        "reason": "Max iterations reached",
                        "iterations_used": 1,
                    }
                ),
                encoding="utf-8",
            )
            p_fail = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_fail["phase"], "needs_human_review")
            self.assertEqual(p_fail["outcome_kind"], "PARTIAL_PROGRESS")
            self.assertEqual(p_fail["reason"], "Max iterations reached")
            fail_path.unlink()

            # Phase: delivered (delivery_scorecard.json)
            (work_dir / "delivery_scorecard.json").write_text(
                json.dumps(
                    {
                        "strategy_id": "quadriflow_sharp_flow_refine_bake",
                        "iterations_used": 2,
                        "max_iterations": 5,
                        "final_verdict": {"score": 96.5},
                        "deliverables": {"glb": "final_retopo.glb"},
                        "attempt_history": [
                            {"iteration": 1, "score": 81.25},
                            {"iteration": 2, "score": 96.5},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            p_delivered = inspect_retopo_progress(work_dir, max_iters=5)
            self.assertEqual(p_delivered["phase"], "delivered")
            self.assertEqual(p_delivered["strategy_id"], "quadriflow_sharp_flow_refine_bake")
            self.assertEqual(p_delivered["iterations_used"], 2)
            self.assertAlmostEqual(p_delivered["best_score"], 96.5)
            self.assertEqual(p_delivered["deliverables"], {"glb": "final_retopo.glb"})
            self.assertEqual(len(p_delivered["attempt_history"]), 2)

        # 4. studio_cancel_job safely cancels a real running retopo subprocess and keeps status="cancelled"
        orig_popen = subprocess.Popen
        spawned_procs: list[subprocess.Popen[str]] = []

        def _spawn_sleep_retopo(_cmd, **kwargs):
            proc = orig_popen(
                [sys.executable, "-c", "import time; print('retopo_running', flush=True); time.sleep(30)"],
                **kwargs,
            )
            spawned_procs.append(proc)
            return proc

        try:
            with mock.patch("pipeline.studio_server.subprocess.Popen", side_effect=_spawn_sleep_retopo):
                slow_job = self._mcp_call(
                    "studio_start_retopo",
                    {"stage_id": "s1", "input_path": str(fake_glb), "max_iters": 4},
                    req_id=7,
                )
            slow_job_id = slow_job["id"]

            # Wait until streaming thread reads child's startup line so process is genuinely running
            ready_deadline = time.monotonic() + 10.0
            while time.monotonic() < ready_deadline:
                st = self._mcp_call("studio_get_job_status", {"job_id": slow_job_id}, req_id=8)["job"]
                if any("retopo_running" in ln for ln in st.get("log_tail", [])):
                    break
                time.sleep(0.05)

            cancel_res = self._mcp_call("studio_cancel_job", {"job_id": slow_job_id}, req_id=9)
            self.assertEqual(cancel_res, {"job_id": slow_job_id, "cancelled": True})

            # Wait for process exit & _stream_retopo cleanup to verify "cancelled" is NOT overwritten by "failed"
            if spawned_procs:
                spawned_procs[-1].wait(timeout=5)
            settle_deadline = time.monotonic() + 5.0
            while time.monotonic() < settle_deadline:
                if slow_job_id not in self.manager._active_procs:
                    break
                time.sleep(0.05)
            time.sleep(0.1)

            after_cancel = self._mcp_call("studio_get_job_status", {"job_id": slow_job_id}, req_id=10)["job"]
            self.assertEqual(after_cancel["status"], "cancelled")
            self.assertEqual(after_cancel["progress"]["phase"], "cancelled")
            self.assertTrue(after_cancel["finished_at"])

            # Cancelling already-cancelled/completed job returns cancelled=False
            second_cancel = self._mcp_call("studio_cancel_job", {"job_id": slow_job_id}, req_id=11)
            self.assertEqual(second_cancel, {"job_id": slow_job_id, "cancelled": False})

            # Unknown job_id on cancel & get_job_status -> -32602
            self.assertEqual(
                self._mcp_call_error("studio_cancel_job", {"job_id": "retopo_unknown_999"}, req_id=12)["code"],
                -32602,
            )
            self.assertEqual(
                self._mcp_call_error("studio_get_job_status", {"job_id": "retopo_unknown_999"}, req_id=13)["code"],
                -32602,
            )
        finally:
            for p in spawned_procs:
                if p.poll() is None:
                    p.kill()
                    p.wait(timeout=5)

    def test_mcp_triage_sync_async_v21_and_rest_compat(self) -> None:
        sample_glb = _write_minimal_glb(Path(self._tmp.name) / "triage_sample.glb")
        fake_v21_profile = {
            "schema_version": "2.1",
            "source_path": str(sample_glb.resolve()),
            "available_backends": {"blender_quadriflow": True, "blender_mesh_tools": True},
            "scene_summary": {
                "mesh_count": 2,
                "shells_welded": 3,
                "total_faces_raw": 12400,
                "welded_non_manifold_edges": 4,
                "has_existing_uv": True,
            },
            "parts": [
                {
                    "part_id": "p_outer_robe",
                    "object_name": "Outer_Robe",
                    "shells_welded": 2,
                    "faces_raw": 8400,
                    "welded_non_manifold_edges": 4,
                    "asset_tags": ["multi_part", "minor_nonmanifold", "thin_sheet"],
                    "recommended_retopo_route": "quadriflow_healed_post_clean_bake",
                    "forbidden_routes": ["raw_quadriflow"],
                },
                {
                    "part_id": "p_ribbon",
                    "object_name": "Side_Ribbon",
                    "shells_welded": 1,
                    "faces_raw": 4000,
                    "welded_non_manifold_edges": 0,
                    "asset_tags": ["multi_part", "thin_sheet", "slender_ribbon"],
                    "recommended_retopo_route": "quadriflow_smooth_flow_refine_bake",
                    "forbidden_routes": ["voxel_seal_quadriflow_bake"],
                },
            ],
        }

        # Bind asset to s1 so studio_run_triage can also test stage asset_path fallback
        self._mcp_call("studio_switch_asset", {"stage_id": "s1", "asset_path": str(sample_glb)}, req_id=1)

        with mock.patch("pipeline.studio_server.triage_asset", return_value=fake_v21_profile) as mocked_triage:
            # 1. MCP studio_run_triage(sync=True) using stage asset_path fallback
            sync_res = self._mcp_call("studio_run_triage", {"stage_id": "s1", "sync": True}, req_id=2)
            self.assertEqual(mocked_triage.call_count, 1)
            self.assertEqual(sync_res["job"]["kind"], "triage")
            self.assertEqual(sync_res["job"]["status"], "completed")
            self.assertEqual(sync_res["profile"]["schema_version"], "2.1")

            summary = sync_res["job"]["result"]
            self.assertEqual(summary["mesh_count"], 2)
            self.assertEqual(summary["total_faces_raw"], 12400)
            self.assertEqual(
                summary["asset_tags"],
                ["minor_nonmanifold", "multi_part", "slender_ribbon", "thin_sheet"],
            )
            self.assertEqual(
                summary["routes_by_part"],
                {
                    "Outer_Robe": "quadriflow_healed_post_clean_bake",
                    "Side_Ribbon": "quadriflow_smooth_flow_refine_bake",
                },
            )
            self.assertEqual(summary["recommended_retopo_route"], "quadriflow_healed_post_clean_bake")

            # Verify latest_triage written to stage & survives persistence reload
            state = self._mcp_call("studio_get_state", {}, req_id=3)
            self.assertEqual(state["stages"]["s1"]["latest_triage"]["asset_tags"], summary["asset_tags"])
            reloaded = StudioStateManager(workspace_dir=Path(self._tmp.name))
            self.assertEqual(reloaded.stages["s1"]["latest_triage"]["mesh_count"], 2)
            self.assertEqual(
                reloaded.stages["s1"]["latest_triage"]["routes_by_part"]["Side_Ribbon"],
                "quadriflow_smooth_flow_refine_bake",
            )

            # 2. MCP studio_run_triage(sync=False) async background execution
            async_res = self._mcp_call(
                "studio_run_triage",
                {"stage_id": "s2", "input_path": str(sample_glb), "sync": False},
                req_id=4,
            )
            self.assertIn("job", async_res)
            triage_job_id = async_res["job"]["id"]
            deadline = time.monotonic() + 10.0
            triage_job: dict | None = None
            while time.monotonic() < deadline:
                triage_job = self._mcp_call("studio_get_job_status", {"job_id": triage_job_id}, req_id=5)["job"]
                if triage_job["status"] in ("completed", "failed"):
                    break
                time.sleep(0.05)
            assert triage_job is not None
            self.assertEqual(triage_job["status"], "completed")
            self.assertEqual(triage_job["result"]["mesh_count"], 2)

            # 3. REST POST /api/blender/triage backward compatibility: returns profile dict directly
            code, rest_profile = _req(
                f"{self.base_url}/api/blender/triage",
                method="POST",
                body={"stage_id": "s1", "input_path": str(sample_glb)},
            )
            self.assertEqual(code, 200)
            self.assertEqual(rest_profile["schema_version"], "2.1")
            self.assertEqual(len(rest_profile["parts"]), 2)
            self.assertNotIn("job", rest_profile)

    def test_mcp_preview_async_error_separation_and_symlink_security(self) -> None:
        # 1. FIX-01: StudioStateManager.start_blender_preview preserves backward-compat sync=False default
        sig = inspect.signature(StudioStateManager.start_blender_preview)
        self.assertIs(sig.parameters["sync"].default, False)

        # 2. FIX-03: Missing Blender (FileNotFoundError) -> -32000; nonexistent asset path -> -32602
        missing_glb = Path(self._tmp.name) / "does_not_exist.glb"
        self.assertEqual(
            self._mcp_call_error(
                "studio_run_triage", {"stage_id": "s1", "input_path": str(missing_glb)}, req_id=1
            )["code"],
            -32602,
        )
        self.assertEqual(
            self._mcp_call_error(
                "studio_switch_asset", {"stage_id": "s1", "asset_path": str(missing_glb)}, req_id=2
            )["code"],
            -32602,
        )
        with mock.patch(
            "pipeline.studio_server.require_blender",
            side_effect=FileNotFoundError("Blender executable unavailable"),
        ):
            missing_blender_err = self._mcp_call_error(
                "studio_trigger_blender_preview", {"stage_id": "s1"}, req_id=3
            )
            self.assertEqual(missing_blender_err["code"], -32000)
            self.assertIn("Blender", missing_blender_err["message"])

        # 3. FIX-01: Async MCP studio_trigger_blender_preview(sync=False) + REST POST /api/blender/render compat
        orig_popen = subprocess.Popen
        spawned_procs: list[subprocess.Popen[str]] = []

        def _spawn_mock_preview(cmd, **kwargs):
            out_dir = Path(cmd[cmd.index("--out") + 1])
            script = (
                "import json, pathlib, sys; "
                "out = pathlib.Path(sys.argv[1]); "
                "report = {'source': 'procedural_open_demo', 'blender_version': '4.3.0', "
                "'cycles_device': 'CPU', 'elapsed_seconds': 0.1, "
                "'summary': {'mesh_count': 1, 'face_count': 256, 'quad_pct': 100.0, 'non_manifold_edges': 0}, "
                "'parts': [], 'renders': {}}; "
                "(out / 'preview_report.json').write_text(json.dumps(report), encoding='utf-8'); "
                "print('Blender 4.3.0 preview ok', flush=True)"
            )
            proc = orig_popen([sys.executable, "-c", script, str(out_dir)], **kwargs)
            spawned_procs.append(proc)
            return proc

        try:
            with (
                mock.patch("pipeline.studio_server.require_blender", return_value="blender"),
                mock.patch("pipeline.studio_server.subprocess.Popen", side_effect=_spawn_mock_preview),
            ):
                async_preview = self._mcp_call(
                    "studio_trigger_blender_preview",
                    {"stage_id": "s1", "res": 256, "samples": 4, "sync": False},
                    req_id=4,
                )
                self.assertEqual(async_preview["kind"], "blender_preview")
                self.assertTrue(async_preview["id"].startswith("render_s1_"))
                preview_job_id = async_preview["id"]

                # Wait for async preview job to finish and confirm queryable via studio_get_job_status
                deadline = time.monotonic() + 10.0
                preview_job: dict | None = None
                while time.monotonic() < deadline:
                    preview_job = self._mcp_call(
                        "studio_get_job_status", {"job_id": preview_job_id}, req_id=5
                    )["job"]
                    if preview_job["status"] in ("completed", "failed", "cancelled"):
                        break
                    time.sleep(0.05)
                assert preview_job is not None
                self.assertEqual(preview_job["kind"], "blender_preview")
                self.assertEqual(preview_job["status"], "completed")

                # REST POST /api/blender/render backward compatibility with default payload {}
                code, rest_render = _req(f"{self.base_url}/api/blender/render", method="POST", body={})
                self.assertEqual(code, 200)
                self.assertEqual(rest_render["kind"], "blender_preview")
                rest_job_id = rest_render["id"]
                rest_deadline = time.monotonic() + 10.0
                while time.monotonic() < rest_deadline:
                    rj = self._mcp_call("studio_get_job_status", {"job_id": rest_job_id}, req_id=6)["job"]
                    if rj["status"] in ("completed", "failed", "cancelled"):
                        break
                    time.sleep(0.05)
                self.assertEqual(
                    self._mcp_call("studio_get_job_status", {"job_id": rest_job_id}, req_id=7)["job"]["status"],
                    "completed",
                )
        finally:
            for p in spawned_procs:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=5)

        # 4. FIX-04: Symlink .glb -> .txt rejected after resolve(strict=True) with -32602
        secret_txt = Path(self._tmp.name) / "secret.txt"
        secret_txt.write_text("sensitive", encoding="utf-8")
        link_glb = Path(self._tmp.name) / "disguised.glb"
        symlink_created = False
        try:
            os.symlink(secret_txt, link_glb)
            symlink_created = True
        except OSError:
            symlink_created = False

        if symlink_created:
            self.assertEqual(
                self._mcp_call_error(
                    "studio_switch_asset", {"stage_id": "s1", "asset_path": str(link_glb)}, req_id=8
                )["code"],
                -32602,
            )
            self.assertEqual(
                self._mcp_call_error(
                    "studio_run_triage", {"stage_id": "s1", "input_path": str(link_glb)}, req_id=9
                )["code"],
                -32602,
            )

    def test_mcp_preview_immediate_cancel_and_stage_asset_fallback(self) -> None:
        stage_glb = _write_minimal_glb(Path(self._tmp.name) / "bound_stage_asset.glb")
        resolved_glb = str(stage_glb.resolve())
        self._mcp_call("studio_switch_asset", {"stage_id": "s2", "asset_path": str(stage_glb)}, req_id=1)

        orig_popen = subprocess.Popen
        spawned_procs: list[subprocess.Popen[str]] = []
        captured_cmds: list[list[str]] = []

        def _spawn_fast_preview(cmd, **kwargs):
            captured_cmds.append(list(cmd))
            out_dir = Path(cmd[cmd.index("--out") + 1])
            script = (
                "import json, pathlib, sys; "
                "out = pathlib.Path(sys.argv[1]); "
                "report = {'source': 'bound_stage_asset.glb', 'blender_version': '4.3.0', "
                "'cycles_device': 'CPU', 'elapsed_seconds': 0.1, "
                "'summary': {'mesh_count': 1, 'face_count': 128, 'quad_pct': 100.0, 'non_manifold_edges': 0}, "
                "'parts': [], 'renders': {}}; "
                "(out / 'preview_report.json').write_text(json.dumps(report), encoding='utf-8')"
            )
            proc = orig_popen([sys.executable, "-c", script, str(out_dir)], **kwargs)
            spawned_procs.append(proc)
            return proc

        def _spawn_slow_preview(cmd, **kwargs):
            captured_cmds.append(list(cmd))
            proc = orig_popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                **kwargs,
            )
            spawned_procs.append(proc)
            return proc

        def _wait_terminal(job_id: str) -> dict:
            deadline = time.monotonic() + 10.0
            last: dict | None = None
            while time.monotonic() < deadline:
                last = self._mcp_call("studio_get_job_status", {"job_id": job_id}, req_id=50)["job"]
                if last["status"] in ("completed", "failed", "cancelled"):
                    return last
                time.sleep(0.05)
            self.fail(f"Job {job_id} did not settle in time: {last}")

        try:
            # 1. MCP preview falls back to stage's bound asset_path when input_path is omitted or empty
            with (
                mock.patch("pipeline.studio_server.require_blender", return_value="blender"),
                mock.patch("pipeline.studio_server.subprocess.Popen", side_effect=_spawn_fast_preview),
            ):
                job_omitted = self._mcp_call(
                    "studio_trigger_blender_preview",
                    {"stage_id": "s2", "res": 256, "samples": 4, "sync": False},
                    req_id=2,
                )
                self.assertEqual(job_omitted["input_path"], resolved_glb)
                self.assertIn("--input", captured_cmds[-1])
                self.assertEqual(captured_cmds[-1][captured_cmds[-1].index("--input") + 1], resolved_glb)
                self.assertEqual(_wait_terminal(job_omitted["id"])["status"], "completed")

                job_empty = self._mcp_call(
                    "studio_trigger_blender_preview",
                    {"stage_id": "s2", "input_path": "", "res": 256, "samples": 4, "sync": False},
                    req_id=3,
                )
                self.assertEqual(job_empty["input_path"], resolved_glb)
                self.assertIn("--input", captured_cmds[-1])
                self.assertEqual(captured_cmds[-1][captured_cmds[-1].index("--input") + 1], resolved_glb)
                self.assertEqual(_wait_terminal(job_empty["id"])["status"], "completed")

                # Unbound stage s1 still renders built-in procedural demo (no --input)
                job_demo = self._mcp_call(
                    "studio_trigger_blender_preview",
                    {"stage_id": "s1", "res": 256, "samples": 4, "sync": False},
                    req_id=4,
                )
                self.assertEqual(job_demo["input_path"], "")
                self.assertNotIn("--input", captured_cmds[-1])
                self.assertEqual(_wait_terminal(job_demo["id"])["status"], "completed")

                # REST POST /api/blender/render keeps Web UI contract (empty input_path renders demo mesh)
                code, rest_demo = _req(
                    f"{self.base_url}/api/blender/render",
                    method="POST",
                    body={"stage_id": "s2", "input_path": "", "res": 256, "samples": 4, "sync": False},
                )
                self.assertEqual(code, 200)
                self.assertEqual(rest_demo["input_path"], "")
                self.assertNotIn("--input", captured_cmds[-1])
                self.assertEqual(_wait_terminal(rest_demo["id"])["status"], "completed")

            # 2. Zero-delay immediate studio_cancel_job right after async preview launch must succeed on 1st try
            with (
                mock.patch("pipeline.studio_server.require_blender", return_value="blender"),
                mock.patch("pipeline.studio_server.subprocess.Popen", side_effect=_spawn_slow_preview),
            ):
                slow_preview = self._mcp_call(
                    "studio_trigger_blender_preview",
                    {"stage_id": "s2", "res": 256, "samples": 64, "sync": False},
                    req_id=5,
                )
                slow_id = slow_preview["id"]
                # Cancel immediately without sleeping or waiting for stdout logs
                cancel_res = self._mcp_call("studio_cancel_job", {"job_id": slow_id}, req_id=6)
                self.assertEqual(cancel_res, {"job_id": slow_id, "cancelled": True})

                spawned_procs[-1].wait(timeout=5)
                settle_deadline = time.monotonic() + 5.0
                while time.monotonic() < settle_deadline:
                    if slow_id not in self.manager._active_procs:
                        break
                    time.sleep(0.05)
                time.sleep(0.1)

                settled = self._mcp_call("studio_get_job_status", {"job_id": slow_id}, req_id=7)["job"]
                self.assertEqual(settled["status"], "cancelled")
                self.assertEqual(settled["progress"]["phase"], "cancelled")
                self.assertTrue(settled["finished_at"])

                second_cancel = self._mcp_call("studio_cancel_job", {"job_id": slow_id}, req_id=8)
                self.assertEqual(second_cancel, {"job_id": slow_id, "cancelled": False})
        finally:
            for p in spawned_procs:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=5)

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

        # Live headless Blender triage via MCP studio_run_triage(sync=True) on synthetic GLB
        synth_glb = _write_minimal_glb(Path(self._tmp.name) / "live_triage_tetra.glb")
        triage_res = self._mcp_call(
            "studio_run_triage",
            {"stage_id": "s3", "input_path": str(synth_glb), "sync": True},
            req_id=99,
        )
        self.assertEqual(triage_res["job"]["status"], "completed")
        self.assertEqual(triage_res["profile"]["schema_version"], "2.1")
        self.assertGreaterEqual(len(triage_res["profile"]["parts"]), 1)
        state = self._mcp_call("studio_get_state", {}, req_id=100)
        self.assertIsNotNone(state["stages"]["s3"]["latest_triage"])
        self.assertGreaterEqual(state["stages"]["s3"]["latest_triage"]["mesh_count"], 1)

    def test_glossary_http_static_and_mcp_search(self) -> None:
        code, full = _req(f"{self.base_url}/api/glossary?limit=150")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(full["total_catalog"], 125)
        self.assertEqual(len(full["categories"]), 10)
        self.assertIn("3D管线", full["domains"])
        self.assertGreaterEqual(len(full["presets"]), 5)

        code, visual = _req(f"{self.base_url}/api/glossary?q=%E9%97%AA%E7%83%81&limit=5")
        self.assertEqual(code, 200)
        terms = [item["term_en"] for item in visual["items"]]
        self.assertTrue(any("Specular Antialiasing" in t or "Mipmaps" in t or "TAA" in t for t in terms))

        # Static asset serving works for modular glossary.js and blocks path traversal
        with urllib.request.urlopen(f"{self.base_url}/static/js/modules/glossary.js", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn(b"StudioApp", resp.read())
        bad_code, _ = _req_raw(f"{self.base_url}/static/..%2Fstudio_server.py", method="GET")
        self.assertEqual(bad_code, 404)
        bad_nested_code, _ = _req_raw(f"{self.base_url}/static/js/..%2F..%2Fpipeline/studio_server.py", method="GET")
        self.assertEqual(bad_nested_code, 404)

        # MCP studio_search_glossary returns structured catalog results
        mcp_res = self._mcp_call(
            "studio_search_glossary",
            {"query": "A-Pose", "domain": "3D管线", "limit": 5},
            req_id=101,
        )
        self.assertGreaterEqual(mcp_res["matched"], 1)
        self.assertEqual(mcp_res["items"][0]["term_en"], "40-deg Open A-Pose")

    def test_mcp_activity_monitor_dispatch_hold_and_breaker(self) -> None:
        # Calling a read-only tool records MCP activity with duration
        self._mcp_call("studio_search_glossary", {"query": "Sheen", "limit": 2}, req_id=201)
        code, act = _req(f"{self.base_url}/api/mcp/activity?limit=10")
        self.assertEqual(code, 200)
        self.assertFalse(act["mcp_dispatch_hold"])
        self.assertGreaterEqual(act["total"], 1)
        self.assertEqual(act["items"][0]["tool_name"], "studio_search_glossary")
        self.assertEqual(act["items"][0]["status"], "ok")

        # Enable MCP Dispatch Hold -> write tools blocked (-32001), read-only tools still allowed
        code, hold_on = _req(f"{self.base_url}/api/mcp/hold", method="POST", body={"hold": True})
        self.assertEqual(code, 200)
        self.assertTrue(hold_on["mcp_dispatch_hold"])

        blocked_err = self._mcp_call_error(
            "studio_create_ticket",
            {"stage_id": "s1", "note": "Should be blocked during hold"},
            req_id=202,
        )
        self.assertEqual(blocked_err["code"], -32001)

        # Read-only MCP tool still works during hold and shows the blocked call
        mcp_act = self._mcp_call("studio_list_mcp_activity", {"status": "blocked", "limit": 5}, req_id=203)
        self.assertTrue(mcp_act["mcp_dispatch_hold"])
        self.assertGreaterEqual(mcp_act["total"], 1)
        self.assertEqual(mcp_act["items"][0]["tool_name"], "studio_create_ticket")

        # Disable hold and verify breaker reset route works cleanly
        code, hold_off = _req(f"{self.base_url}/api/mcp/hold", method="POST", body={"hold": False})
        self.assertEqual(code, 200)
        self.assertFalse(hold_off["mcp_dispatch_hold"])
        code, cb = _req(f"{self.base_url}/api/circuit-breaker/reset", method="POST", body={})
        self.assertEqual(code, 200)
        self.assertFalse(cb["tripped"])
        self.assertEqual(cb["consecutive_failures"], 0)

        # Node graph layout persistence + static CSS/JS asset delivery
        code, saved_layout = _req(
            f"{self.base_url}/api/graph/layout",
            method="POST",
            body={
                "nodes": {"n_brief": {"x": 50, "y": 60}, "n_turnaround": {"x": 360, "y": 60}},
                "custom_edges": [{"from": "n_brief", "to": "n_modeling"}],
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(saved_layout["nodes"]["n_brief"], {"x": 50, "y": 60})
        self.assertEqual(len(saved_layout["custom_edges"]), 1)
        with urllib.request.urlopen(f"{self.base_url}/static/css/node_graph.css", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn(b".ng-node", resp.read())
        with urllib.request.urlopen(f"{self.base_url}/static/js/modules/node_graph.js", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn(b"DEFAULT_EDGES", resp.read())

        # Redesigned splash assets, offline WOFF2 font delivery & sound import UI hooks
        with urllib.request.urlopen(f"{self.base_url}/", timeout=10) as resp:
            root_html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            for marker in (
                'id="splash-horizon"',
                'id="splash-word-hello"',
                'id="splash-word-neko"',
                'id="splash-sound-popover"',
                'id="splash-snd-file"',
                'id="ob-btn-splash-sound"',
            ):
                self.assertIn(marker, root_html)
        with urllib.request.urlopen(
            f"{self.base_url}/static/fonts/orbitron-600.woff2", timeout=10
        ) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Content-Type"), "font/woff2")
            self.assertTrue(resp.read().startswith(b"wOF2"))
        bad_font_code, _ = _req_raw(f"{self.base_url}/static/fonts/..%2F..%2Fpipeline/studio_server.py", method="GET")
        self.assertEqual(bad_font_code, 404)
        with urllib.request.urlopen(f"{self.base_url}/static/css/splash.css", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn(b"orbitron-600.woff2", resp.read())
        with urllib.request.urlopen(f"{self.base_url}/static/js/modules/splash.js", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            splash_js = resp.read()
            self.assertIn(b"initSplash", splash_js)
            self.assertIn(b"nekobell", splash_js)

    def test_edit_then_use_old_and_new_tickets(self) -> None:
        _, old = self._stage_req("/api/tickets", "POST", stage_id="s1", note="before")
        title, note = "建模检查 <b>test</b>", "Check <b>notes</b>"
        _, stage = self._stage_req("/api/stages/%731", "PATCH", title=title, note=note)
        self.assertEqual((stage["id"], stage["short"], stage["title"], stage["note"]), ("s1", "S1", title, note))
        self._stage_req("/api/stage/select", "POST", stage_id="s2")
        self._stage_req("/api/stage/select", "POST", stage_id="s1")
        _, new = self._stage_req("/api/tickets", "POST", note="after")
        for ticket in (old, new):
            self.assertTrue(ticket["id"].startswith("S1-"))
            _, updated = self._stage_req(f"/api/tickets/s1/{ticket['id']}", "PATCH", note="checked")
            self.assertEqual(updated["note"], "checked")
        _, dispatched = self._stage_req("/api/dispatch", "POST", agent_id="manual_pack", stage_id="s1", mode="dry_run")
        self.assertEqual(dispatched["payload"]["stage_title"], title)
        self.assertEqual(dispatched["payload"]["stage_note"], note)
        self.assertIn(title, dispatched["prompt"])
        self.assertIn(note, dispatched["prompt"])
        tickets = self._mcp_call("studio_list_tickets", {"stage_id": "s1"}, req_id=1)["tickets"]
        self.assertEqual([t["id"] for t in tickets], [old["id"], new["id"]])
        self._stage_req("/api/gate", "POST", stage_id="s1", decision="approve")
        logs = self._stage_req("/api/state")[1]["logs"]
        for tag in ("STAGE", "GATE"):
            self.assertTrue(any(log["tag"] == tag and title in log["msg"] and note in log["msg"] for log in logs))
        for ticket in (old, new):
            self.assertTrue(self._stage_req(f"/api/tickets/s1/{ticket['id']}", "DELETE")[1]["deleted"])

    def test_custom_stages_and_selection_survive_restart(self) -> None:
        code, stage = self._stage_req("/api/stages", "POST", name="Review", note="draft")
        self.assertEqual(code, 201)
        self.assertEqual((stage["id"], stage["short"]), ("s4", "S4"))
        _, second = self._stage_req("/api/stages", "POST", title="Next")
        self.assertNotEqual(second["short"], stage["short"])
        self._stage_req("/api/stages/s4", "PATCH", note="updated")
        self._stage_req("/api/stages/s1", "PATCH", title="Renamed")
        self._stage_req("/api/stage/select", "POST", stage_id="s4")
        self._stop_server()
        self._start_server()
        state = self._stage_req("/api/state")[1]
        self.assertEqual(list(state["stages"]), ["s1", "s2", "s3", "s4", "s5"])
        self.assertEqual(state["active_stage"], "s4")
        self.assertEqual(state["stages"]["s1"]["title"], "Renamed")
        self.assertEqual((state["stages"]["s4"]["title"], state["stages"]["s4"]["note"]), ("Review", "updated"))

    def test_legacy_history_and_missing_active_stage(self) -> None:
        self._stop_server()
        history = {
            "tickets": [{"id": "old"}],
            "latest_render": {"source": "demo"},
            "snapshots": [{"name": "original"}],
            "metrics": [{"label": "Faces"}],
            "gate_checks": [{"text": "Approved", "ok": True}],
        }
        path = Path(self._tmp.name) / "studio_state.json"
        path.write_text(json.dumps({"active_stage": "missing", "stages": {"s2": history}}), encoding="utf-8")
        self._start_server()
        state = self._stage_req("/api/state")[1]
        self.assertEqual(list(state["stages"]), ["s2"])
        self.assertEqual(state["active_stage"], "s2")
        stage = state["stages"]["s2"]
        self.assertEqual((stage["short"], stage["title"], stage["note"]), ("S2", "S2", ""))
        self.assertEqual(stage["tickets"][0]["id"], "old")
        self.assertEqual(stage["tickets"][0]["status"], "open")
        for key in ("latest_render", "snapshots", "metrics", "gate_checks"):
            self.assertEqual(stage[key], history[key])

    def test_stage_validation(self) -> None:
        for path, method, body, status in (
            ("/api/stages", "POST", {"title": "   "}, 400),
            ("/api/stages", "POST", {"title": "x" * 41}, 400),
            ("/api/stages/s1", "PATCH", {"note": "y" * 301}, 400),
            ("/api/stages/s1", "PATCH", {"id": "s7", "short": "custom"}, 400),
            ("/api/stages/unknown", "PATCH", {"title": "unknown"}, 404),
            ("/api/stages/unknown", "DELETE", {}, 404),
        ):
            with self.subTest(path=path, status=status), self.assertRaises(urllib.error.HTTPError) as err:
                self._stage_req(path, method, **body)
            self.assertEqual(err.exception.code, status)
        _, stage = self._stage_req("/api/stages/s1", "PATCH", title="Valid", id="s7", short="custom")
        self.assertEqual((stage["id"], stage["short"]), ("s1", "S1"))

    def test_empty_stage_delete_selection_restart_and_id_retirement(self) -> None:
        workspace = Path(self._tmp.name)
        render = workspace / "renders" / "render_s4_fixture"
        render.mkdir(parents=True, exist_ok=True)
        (render / "preview.png").write_bytes(b"unchanged")
        self._stage_req("/api/stages", "POST", title="<b>Temporary</b>", note="only text")
        code, response = self._stage_req("/api/stages/%734", "DELETE")
        self.assertEqual((code, response), (200, {"deleted": "s4", "active_stage": "s1"}))
        self._stage_req("/api/stage/select", "POST", stage_id="s2")
        self.assertEqual(self._stage_req("/api/stages/s2", "DELETE")[1]["active_stage"], "s1")
        self._stop_server()
        self._start_server()
        state = self._stage_req("/api/state")[1]
        self.assertEqual(list(state["stages"]), ["s1", "s3"])
        self.assertEqual(state["active_stage"], "s1")
        self.assertEqual((render / "preview.png").read_bytes(), b"unchanged")
        self.assertEqual(self._stage_req("/api/stages", "POST", title="Next")[1]["id"], "s5")
        self._stage_req("/api/stages/s5", "DELETE")
        self._stage_req("/api/stages/s1", "DELETE")
        self._assert_stage_delete_error("s3", "stageDeleteLast")

        # Switching to lifecycle_5 allows deleting an untouched concept_2d slot (metric val='Pending')
        self._stage_req("/api/workflow/preset", "POST", preset="lifecycle_5")
        code_life, life_del = self._stage_req("/api/stages/s0_2d", "DELETE")
        self.assertEqual(code_life, 200)
        self.assertEqual(life_del["active_stage"], "s1_gen")

    def test_delete_legacy_stage_ids_and_invalid_counters(self) -> None:
        path = Path(self._tmp.name) / "studio_state.json"
        for counter in ({}, {"next_stage_number": True}, {"next_stage_number": -1}):
            with self.subTest(counter=counter):
                self._stop_server()
                path.write_text(json.dumps({"stages": {"s1": {}, "s4": {"short": "S6"}}, **counter}), encoding="utf-8")
                self._start_server()
                self._stage_req("/api/stages/s4", "DELETE")
                self._stop_server()
                self._start_server()
                stage = self._stage_req("/api/stages", "POST", title="Fresh")[1]
                self.assertEqual((stage["id"], stage["short"]), ("s7", "S7"))

    def test_delete_protects_each_type_of_existing_record(self) -> None:
        for fields in (
            {"tickets": [{"id": "S2-local"}]},
            {"latest_render": {}},
            {"latest_triage": {"mesh_count": 1}},
            {"turnaround_bundle": {"run_id": "trn_1"}},
            {"snapshots": [{"id": "candidate"}]},
            {"status": "passed"},
            {"status": "blocked"},
            {"gate_checks": [{"ok": True}]},
            {"asset_path": "sample.glb"},
            {"metrics": [{"val": "10"}]},
        ):
            with self.subTest(fields=fields):
                with patch.dict(self.manager.stages["s2"], fields):
                    self._assert_stage_delete_error("s2", "stageDeleteHasRecords")
        with patch.object(self.manager, "_save_persisted", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.manager.delete_stage("s1")
        self.assertEqual(list(self.manager.stages), ["s1", "s2", "s3"])
        self.assertEqual(self.manager.active_stage, "s1")

    def test_delete_waits_for_cancelled_cli_process_to_actually_exit(self) -> None:
        waiting, release = threading.Event(), threading.Event()
        proc = MagicMock()
        proc.poll.side_effect = lambda: -1 if release.is_set() else None
        proc.stdout.__iter__.side_effect = lambda: iter([])

        def wait():
            waiting.set()
            if not release.wait(8):
                raise TimeoutError("worker still waiting")
            return -1

        proc.wait.side_effect = wait
        _, agent = self._stage_req("/api/agents", "POST", name="Local QA", kind="cli", command=f'"{sys.executable}"')
        with patch("pipeline.studio_server.subprocess.Popen", return_value=proc):
            try:
                _, payload = self._stage_req("/api/dispatch", "POST", stage_id="s2", agent_id=agent["id"], mode="live")
                jid = payload["job"]["id"]
                self.assertTrue(waiting.wait(5))
                self._assert_stage_delete_error("s2", "stageDeleteBusy")
                self.assertTrue(self._stage_req(f"/api/jobs/{jid}/cancel", "POST")[1]["cancelled"])
                self.assertFalse(self._stage_req(f"/api/jobs/{jid}/cancel", "POST")[1]["cancelled"])
                self._assert_stage_delete_error("s2", "stageDeleteBusy")
            finally:
                release.set()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with self.manager._lock:
                    if jid not in self.manager._active_procs:
                        break
                time.sleep(0.01)
            else:
                self.fail("worker did not release the cancelled process")
        self.assertEqual(self._stage_req("/api/stages/s2", "DELETE")[0], 200)

        # Acked MCP dispatch ("claimed") also blocks stage deletion until server reset
        self._stage_req("/api/dispatch", "POST", stage_id="s3", agent_id="mcp_bridge")
        self._mcp_call("studio_pull_dispatch", {"stage_id": "s3", "ack": True}, req_id=301)
        self._assert_stage_delete_error("s3", "stageDeleteBusy")

    def test_delete_blocks_triage_but_keeps_its_files(self) -> None:
        entered, release = threading.Event(), threading.Event()
        source = Path(self._tmp.name) / "fixture.glb"
        source.touch()

        def triage(_path, out_dir, **_kwargs):
            (out_dir / "profile.json").write_text("{}", encoding="utf-8")
            entered.set()
            if not release.wait(8):
                raise TimeoutError("triage still waiting")
            return {}

        with patch("pipeline.studio_server.triage_asset", side_effect=triage), ThreadPoolExecutor() as pool:
            task = pool.submit(self.manager.start_triage, "s2", str(source), sync=True)
            try:
                self.assertTrue(entered.wait(5))
                self._assert_stage_delete_error("s2", "stageDeleteBusy")
            finally:
                release.set()
            task.result(timeout=5)
        # Clear latest_triage record in memory to confirm triage files on disk remain untouched when an empty stage deletes
        with self.manager._lock:
            self.manager.stages["s2"]["latest_triage"] = None
        self.assertEqual(self._stage_req("/api/stages/s2", "DELETE")[0], 200)
        self.assertEqual(len(list((Path(self._tmp.name) / "triage").glob("*/profile.json"))), 1)

    def test_delete_races_dispatch_and_render_without_orphans(self) -> None:
        def race(left, right):
            barrier = threading.Barrier(2)

            def invoke(action):
                barrier.wait(5)
                try:
                    return action()
                except urllib.error.HTTPError as exc:
                    with exc:
                        return exc.code, json.load(exc)

            with ThreadPoolExecutor(max_workers=2) as pool:
                a = pool.submit(invoke, left)
                b = pool.submit(invoke, right)
                return a.result(timeout=10), b.result(timeout=10)

        deleted, dispatched = race(
            lambda: self._stage_req("/api/stages/s2", "DELETE"),
            lambda: self._stage_req("/api/dispatch", "POST", stage_id="s2", agent_id="mcp_bridge"),
        )
        jobs = [job for job in self.manager.jobs.values() if job["stage_id"] == "s2"]
        if deleted[0] == 200:
            self.assertEqual(dispatched, (404, {"error": "stageNotFound"}))
            self.assertEqual((jobs, self.manager.mcp_queue), ([], []))
        else:
            self.assertEqual(deleted, (409, {"error": "stageDeleteBusy"}))
            self.assertEqual(dispatched[0], 200)
            self.assertEqual(jobs[0]["status"], "waiting_mcp_consumer")
            self.assertEqual(self.manager.mcp_queue[0]["payload"]["stage_id"], "s2")
            self._assert_stage_delete_error("s2", "stageDeleteBusy")

        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        original_fail = self.manager._fail_stage_job

        def spawn(*_args, **_kwargs):
            proc = MagicMock()
            proc.poll.side_effect = lambda: 1 if release.is_set() else None

            def wait():
                entered.set()
                release.wait(8)
                return 1

            proc.stdout.__iter__.side_effect = lambda: iter([])
            proc.wait.side_effect = wait
            return proc

        def fail(job, error_msg=""):
            original_fail(job, error_msg)
            finished.set()

        with patch("pipeline.studio_server.require_blender", return_value="blender"), patch(
            "pipeline.studio_server.subprocess.Popen", side_effect=spawn
        ), patch.object(self.manager, "_fail_stage_job", side_effect=fail):
            try:
                deleted, rendered = race(
                    lambda: self._stage_req("/api/stages/s3", "DELETE"),
                    lambda: self._stage_req("/api/blender/render", "POST", stage_id="s3"),
                )
                dirs = list((Path(self._tmp.name) / "renders").glob("render_s3_*"))
                jobs = [job for job in self.manager.jobs.values() if job["stage_id"] == "s3"]
                if deleted[0] == 200:
                    self.assertEqual(rendered, (404, {"error": "stageNotFound"}))
                    self.assertEqual((dirs, jobs), ([], []))
                    self.assertFalse(entered.is_set())
                else:
                    self.assertEqual(deleted, (409, {"error": "stageDeleteBusy"}))
                    self.assertEqual(rendered[0], 200)
                    self.assertEqual((len(dirs), len(jobs)), (1, 1))
                    self.assertTrue(entered.wait(5))
                    release.set()
                    self.assertTrue(finished.wait(5))
                    self.assertEqual(self._stage_req("/api/stages/s3", "DELETE")[0], 200)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    self._stage_req("/api/blender/render", "POST", stage_id="s3")
                self.assertEqual(err.exception.code, 404)
            finally:
                release.set()

    def test_ui_stage_translations_and_no_remote_urls(self) -> None:
        for url_path in (
            "/",
            "/static/css/left_rail.css",
            "/static/css/topbar.css",
            "/static/js/core/api.js",
            "/static/js/core/i18n.js",
            "/static/js/core/store.js",
            "/static/js/modules/left_rail.js",
            "/static/js/modules/topbar.js",
        ):
            with urllib.request.urlopen(f"{self.base_url}{url_path}", timeout=10) as response:
                content = response.read().decode("utf-8")
            self.assertNotRegex(
                content,
                r"(?i)https?://(?!(?:127\.0\.0\.1|localhost)\b)|(?:src|href)\s*=\s*['\"]//",
                msg=url_path,
            )

        with urllib.request.urlopen(f"{self.base_url}/static/js/core/i18n.js", timeout=10) as response:
            i18n_js = response.read().decode("utf-8")
        keys = []
        for lang in ("zh", "en"):
            block = re.search(rf"(?ms)^  {lang}: \{{(.*?)^  \}},", i18n_js)
            self.assertIsNotNone(block)
            keys.append(set(re.findall(r"(?:^\s*|,\s*)(stage\w+)\s*:", block[1], re.M)))
        self.assertTrue(
            {
                "stageAdd",
                "stageEdit",
                "stageTitle",
                "stageNote",
                "stageSave",
                "stageCancel",
                "stageDelete",
                "stageDeletePrompt",
                "stageDeleteAccept",
                "stageDeleteCancel",
                "stageDeleteLast",
                "stageDeleteBusy",
                "stageDeleteHasRecords",
                "stageDeleteNotFound",
                "stageDeleteFailed",
            }
            <= keys[0]
        )
        self.assertEqual(*keys)


if __name__ == "__main__":
    unittest.main()
