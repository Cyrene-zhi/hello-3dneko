"""Verify the conforming cloth split and the mesh-to-hair CLI contracts."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.config import DEFAULT_BLENDER_EXE, REPO_ROOT, require_blender


class ChordAndHairContracts(unittest.TestCase):
    def test_quad_strip_and_shell_rebuild_export(self):
        try:
            blender = require_blender(DEFAULT_BLENDER_EXE)
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        script = REPO_ROOT / "tests" / "p2_chords_hair_fixtures.py"
        with TemporaryDirectory() as name:
            work = Path(name)
            source = work / "source.blend"
            fixture = subprocess.run(
                [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script), "--", str(source)],
                capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False,
            )
            self.assertEqual(fixture.returncode, 0, fixture.stdout[-2000:] + fixture.stderr[-4000:])

            out = work / "rebuilt"
            cli = [sys.executable, str(REPO_ROOT / "run_pipeline.py"), "hair-rebuild",
                   "--input", str(source), "--samples", "12", "--no-render"]
            rebuilt = subprocess.run([*cli, "--out", str(out)], capture_output=True, encoding="utf-8",
                                     errors="replace", timeout=120, check=False)
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stdout[-2000:] + rebuilt.stderr[-4000:])
            report = json.loads((out / "hair_rebuild_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["source"]["shells"], 2)
            self.assertEqual(report["source"]["auto_probed_shells"], 2)
            self.assertEqual(report["quad_ratio"], 1.0)
            self.assertEqual(report["glb_reimport"], {
                "shells": 2, "non_manifold_edges": 0, "blocked_gap_rays": [],
                "provenance": {"valid": True, "strands": 2, "source_groups": 2},
            })
            self.assertTrue((out / "anime_hair_rebuilt.glb").is_file())

            gap = work / "blocked.json"
            gap.write_text(json.dumps({"gap_rays": [{"start": [-0.12, 0, 0.36], "end": [0.12, 0, 0.36]}]}),
                           encoding="utf-8")
            rejected = work / "rejected"
            failure = subprocess.run([*cli, "--out", str(rejected), "--gap-json", str(gap)],
                                     capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("already blocked in the source", failure.stdout + failure.stderr)
            self.assertFalse((rejected / "anime_hair_rebuilt.glb").exists())

            joined = work / "joined"
            joined_cli = [sys.executable, str(REPO_ROOT / "run_pipeline.py"), "hair-rebuild",
                          "--input", str(work / "root-join.blend"), "--out", str(joined), "--samples", "12", "--no-render"]
            result = subprocess.run(joined_cli, capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=120, check=False)
            self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr[-4000:])
            joined_report = json.loads((joined / "hair_rebuild_report.json").read_text(encoding="utf-8"))
            self.assertEqual(joined_report["source"]["shells"], 1)
            self.assertEqual(joined_report["glb_reimport"]["provenance"], {"valid": True, "strands": 2, "source_groups": 1})
            mapping = json.loads((joined / "source_strand_map.json").read_text(encoding="utf-8"))
            self.assertEqual(mapping, [{"strand_id": 0, "source_shell": 0}, {"strand_id": 1, "source_shell": 0}])
            controls = json.loads((joined / "extracted_strands.json").read_text(encoding="utf-8"))
            self.assertEqual([(row["strand_id"], row["source_shell"]) for row in controls], [(0, 0), (1, 0)])
