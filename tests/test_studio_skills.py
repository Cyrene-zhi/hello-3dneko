"""Tests for Skill-driven repair capability nodes, Markdown reader, and Agent/MCP dispatch."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from pipeline.studio_server import create_studio_server
from pipeline.studio_skills import (
    SKILL_NODE_CATALOG,
    build_skill_repair_instruction,
    list_skill_nodes,
    read_skill_document,
)


def _req(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class StudioSkillNodesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.server, self.manager = create_studio_server(
            host="127.0.0.1",
            port=0,
            workspace_dir=Path(self._tmp.name),
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=5)
        self._tmp.cleanup()

    def test_all_nine_skill_nodes_map_to_real_skill_markdown(self) -> None:
        nodes = list_skill_nodes()
        self.assertEqual(len(nodes), len(SKILL_NODE_CATALOG))
        self.assertGreaterEqual(len(nodes), 9)
        ids = {n["id"] for n in nodes}
        for expected in (
            "skill_triage",
            "skill_retopo",
            "skill_visual_cull",
            "skill_uv_bake",
            "skill_uv_hd_retex",
            "skill_hair_rebuild",
            "skill_cloth_rig",
            "skill_gre_hardsurface",
            "skill_springbone_glb",
        ):
            self.assertIn(expected, ids)
        for node in nodes:
            self.assertTrue(node["available"], f"Skill files missing for {node['id']}")
            self.assertTrue(all(doc["exists"] and doc["bytes"] > 0 for doc in node["skill_docs"]))

    def test_read_skill_and_build_repair_instruction_for_uv_hd_retex(self) -> None:
        doc = read_skill_document("skill_uv_hd_retex")
        self.assertEqual(doc["skill"]["code"], "S-RTX")
        paths = [d["rel_path"] for d in doc["documents"]]
        self.assertIn("skills/hello-3dneko-pipeline/SKILL.md", paths)
        self.assertIn("skills/hello-3dneko-pipeline/references/uv-bake-and-hd-retex-sop.md", paths)

        pack = build_skill_repair_instruction(
            "skill_uv_hd_retex",
            asset_path="character_mesh.glb",
            custom_note="Focus on crisp eyes and cuff details",
        )
        self.assertIn("MANDATORY FIRST STEP", pack["instruction"])
        self.assertIn("uv-bake-and-hd-retex-sop.md", pack["instruction"])
        self.assertIn("character_mesh.glb", pack["instruction"])
        self.assertIn("uv-hd-retex", pack["cli_example"])
        self.assertIn("Focus on crisp eyes", pack["instruction"])

        with self.assertRaises(KeyError):
            read_skill_document("nonexistent_skill")

    def test_http_skill_routes_graph_persistence_and_mcp_tools(self) -> None:
        # 1. GET /api/skills lists all capability nodes
        code, listing = _req(f"{self.base_url}/api/skills")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(listing["skills"]), 9)

        # 2. GET /api/skills/skill_uv_hd_retex returns full docs + repair prompt preview
        code, detail = _req(f"{self.base_url}/api/skills/skill_uv_hd_retex")
        self.assertEqual(code, 200)
        self.assertEqual(detail["skill"]["id"], "skill_uv_hd_retex")
        self.assertIn("uv-hd-retex", detail["repair_prompt_preview"])

        # Unknown skill -> 404
        code, err = _req(f"{self.base_url}/api/skills/not_a_real_skill")
        self.assertEqual(code, 404)
        self.assertIn("error", err)

        # 3. POST /api/skills/dispatch enqueues Skill-guided repair task into MCP agent
        code, dispatched = _req(
            f"{self.base_url}/api/skills/dispatch",
            method="POST",
            body={
                "skill_id": "skill_uv_hd_retex",
                "agent_id": "mcp_bridge",
                "asset_path": "demo_mesh.glb",
                "instruction": "Repaint blurry eyes",
                "mode": "dry_run",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(dispatched["skill"]["id"], "skill_uv_hd_retex")
        self.assertIn("uv-bake-and-hd-retex-sop.md", dispatched["prompt"])
        self.assertIn("Repaint blurry eyes", dispatched["prompt"])
        self.assertEqual(dispatched["job"]["status"], "waiting_mcp_consumer")

        # 4. Graph layout preserves skill_id on custom nodes
        code, saved = _req(
            f"{self.base_url}/api/graph/layout",
            method="POST",
            body={
                "custom_nodes": [
                    {
                        "id": "sk_uv_hd_retex_1",
                        "code": "S-RTX",
                        "title": "UV HD Retexture",
                        "category": "uv_texture",
                        "accent": "#ec4899",
                        "skill_id": "skill_uv_hd_retex",
                        "cli_template": 'python run_pipeline.py uv-hd-retex prepare --input "{asset}"',
                    }
                ]
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(saved["custom_nodes"][0]["skill_id"], "skill_uv_hd_retex")

        # 5. MCP JSON-RPC tools: studio_list_skill_nodes & studio_read_skill_node
        code, mcp_list = _req(
            f"{self.base_url}/mcp",
            method="POST",
            body={
                "jsonrpc": "2.0",
                "id": 91,
                "method": "tools/call",
                "params": {"name": "studio_list_skill_nodes", "arguments": {}},
            },
        )
        self.assertEqual(code, 200)
        list_payload = json.loads(mcp_list["result"]["content"][0]["text"])
        self.assertGreaterEqual(len(list_payload["skills"]), 9)

        code, mcp_read = _req(
            f"{self.base_url}/mcp",
            method="POST",
            body={
                "jsonrpc": "2.0",
                "id": 92,
                "method": "tools/call",
                "params": {"name": "studio_read_skill_node", "arguments": {"skill_id": "skill_cloth_rig"}},
            },
        )
        self.assertEqual(code, 200)
        read_payload = json.loads(mcp_read["result"]["content"][0]["text"])
        self.assertEqual(read_payload["skill"]["code"], "S-CLT")
        self.assertTrue(any("hair-and-cloth-rig-sop.md" in d["rel_path"] for d in read_payload["documents"]))


if __name__ == "__main__":
    unittest.main()
