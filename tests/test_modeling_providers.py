# SPDX-License-Identifier: Apache-2.0
"""Offline tests for open AI 3D modeling providers, persistence, and safe resume."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from pipeline.studio_server import StudioStateManager, create_studio_server


def _req(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


class _FakeModelingProvider:
    id = "rodin_cli"
    name = "Fake Rodin"

    def __init__(self, *, fail_first_poll: bool = False) -> None:
        self.submit_calls = 0
        self.poll_calls = 0
        self.download_calls = 0
        self.fail_first_poll = fail_first_poll

    def submit(self, req):
        del req
        self.submit_calls += 1
        return {"external_id": f"ext-gen-{self.submit_calls:03d}", "status": "queued"}

    def poll(self, external_id: str, req):
        del external_id, req
        self.poll_calls += 1
        if self.fail_first_poll and self.poll_calls == 1:
            raise RuntimeError("Transient network timeout after submit")
        if self.poll_calls == 1:
            return {"status": "running", "phase": "generating", "percent": 55, "detail": "Generating mesh"}
        return {"status": "completed", "phase": "ready_to_download", "percent": 95, "detail": "Ready"}

    def download(self, external_id: str, out_dir: Path, req):
        del req
        self.download_calls += 1
        out_dir.mkdir(parents=True, exist_ok=True)
        glb = out_dir / f"{external_id}.glb"
        glb.write_bytes(b"glTF\x02\x00\x00\x00fakeglb")
        return {
            "files": [{"name": glb.name, "path": str(glb), "bytes": glb.stat().st_size}],
            "primary_asset": str(glb),
        }


class StudioModelingProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "ws"
        self.server, self.manager = create_studio_server(host="127.0.0.1", port=0, workspace_dir=self.ws)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self._tmp.cleanup()

    def test_providers_dry_run_submit_poll_download_and_idempotent_resume(self) -> None:
        code, provs = _req(f"{self.base_url}/api/modeling/providers")
        self.assertEqual(code, 200)
        ids = {p["id"] for p in provs["providers"]}
        self.assertEqual(ids, {"rodin_cli", "generic_http"})

        # Switch to 5-stage lifecycle and dry-run via MCP studio_start_3d_generation
        _req(f"{self.base_url}/api/workflow/preset", method="POST", body={"preset": "lifecycle_5"})
        code, rpc = _req(
            f"{self.base_url}/mcp",
            method="POST",
            body={
                "jsonrpc": "2.0",
                "id": 401,
                "method": "tools/call",
                "params": {
                    "name": "studio_start_3d_generation",
                    "arguments": {
                        "stage_id": "s1_gen",
                        "provider": "rodin_cli",
                        "prompt": "Stylized crystal lantern",
                        "dry_run": True,
                    },
                },
            },
        )
        self.assertEqual(code, 200)
        plan = json.loads(rpc["result"]["content"][0]["text"])
        self.assertEqual(plan["status"], "dry_run")

        # Live submit + poll + download with fake provider -> binds asset_path & persists external_id
        fake = _FakeModelingProvider()
        with mock.patch.object(self.manager, "_get_modeling_provider", return_value=fake):
            res = self.manager.start_modeling_job(
                stage_id="s1_gen",
                provider="rodin_cli",
                prompt="Stylized crystal lantern",
                dry_run=False,
                sync=True,
                poll_interval_sec=0.0,
            )
        self.assertEqual(fake.submit_calls, 1)
        self.assertEqual(fake.download_calls, 1)
        self.assertEqual(res["external_id"], "ext-gen-001")
        self.assertEqual(res["job"]["status"], "completed")
        self.assertTrue(Path(res["job"]["output_asset"]).is_file())
        self.assertEqual(self.manager.stages["s1_gen"]["asset_path"], res["job"]["output_asset"])

        # Simulate network interruption during poll -> external_id persisted -> resume NEVER re-submits
        flaky = _FakeModelingProvider(fail_first_poll=True)
        with mock.patch.object(self.manager, "_get_modeling_provider", return_value=flaky):
            interrupted = self.manager.start_modeling_job(
                stage_id="s1_gen",
                provider="rodin_cli",
                prompt="Interrupted lantern",
                dry_run=False,
                sync=True,
                poll_interval_sec=0.0,
            )
        self.assertEqual(flaky.submit_calls, 1)
        self.assertEqual(interrupted["job"]["status"], "interrupted_recoverable")
        jid = interrupted["job"]["id"]

        # Reload manager from same workspace (simulating restart) and resume polling via HTTP route
        reloaded = StudioStateManager(workspace_dir=self.ws)
        self.assertIn(jid, reloaded.jobs)
        self.assertEqual(reloaded.jobs[jid]["external_id"], "ext-gen-001")

        with mock.patch.object(self.manager, "_get_modeling_provider", return_value=flaky):
            code, resumed = _req(
                f"{self.base_url}/api/modeling/jobs/{jid}/resume",
                method="POST",
                body={"sync": True},
            )
        self.assertEqual(code, 200)
        self.assertTrue(resumed["resumed"])
        self.assertEqual(resumed["job"]["status"], "completed")
        # Crucial idempotency assertion: submit was still only called ONCE!
        self.assertEqual(flaky.submit_calls, 1)
        self.assertEqual(flaky.download_calls, 1)


if __name__ == "__main__":
    unittest.main()
