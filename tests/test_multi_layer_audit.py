from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pipeline.config import DEFAULT_BLENDER_EXE, require_blender

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / "run_pipeline.py"

BUILD_LAYERED_FIXTURE = r"""
import math
import sys
from pathlib import Path
import bmesh
import bpy

argv = sys.argv[sys.argv.index("--") + 1 :]
out_path = Path(argv[0])
dent_depth = float(argv[1])  # 0.0 for clean, >0 to push outer shell inside inner shell

bpy.ops.wm.read_factory_settings(use_empty=True)

def make_cylinder(name, radius, height, segs=32, rings=12, dent=0.0):
    bm = bmesh.new()
    ring_verts = []
    for r in range(rings + 1):
        z = height * (r / rings)
        row = []
        for s in range(segs):
            ang = 2.0 * math.pi * (s / segs)
            rad = radius
            if dent > 0.0 and 0.25 <= (r / rings) <= 0.75 and abs(ang) < 0.45:
                rad = radius - dent
            row.append(bm.verts.new((rad * math.cos(ang), rad * math.sin(ang), z)))
        ring_verts.append(row)
    for r in range(rings):
        for s in range(segs):
            s1 = (s + 1) % segs
            bm.faces.new((ring_verts[r][s], ring_verts[r][s1], ring_verts[r + 1][s1], ring_verts[r + 1][s]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj

make_cylinder("InnerShell", radius=0.200, height=0.80)
make_cylinder("OuterShell", radius=0.220, height=0.80, dent=dent_depth)

bpy.ops.wm.save_as_mainfile(filepath=str(out_path))
"""


class MultiLayerAuditTests(unittest.TestCase):
    def _run_case(self, blender_exe: str, root: Path, name: str, dent_m: float) -> dict:
        fixture_py = root / "make_layered.py"
        if not fixture_py.exists():
            fixture_py.write_text(BUILD_LAYERED_FIXTURE, encoding="utf-8")
        blend = root / f"{name}.blend"
        out_json = root / f"{name}.json"
        subprocess.run(
            [str(blender_exe), "-b", "--python-exit-code", "1", "--python", str(fixture_py), "--", str(blend), str(dent_m)],
            check=True,
            capture_output=True,
            text=True,
        )
        proc = subprocess.run(
            [
                sys.executable, str(CLI), "cloth-audit",
                "--asset", str(blend),
                "--layer-pair", "OuterShell:InnerShell",
                "--threshold-mm", "8.0",
                "--out-json", str(out_json),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, int(dent_m > 0), f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        self.assertTrue(out_json.is_file(), proc.stdout + proc.stderr)
        report = json.loads(out_json.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(proc.stdout), report)
        return report

    def test_detects_penetration_and_passes_clean_clearance(self) -> None:
        try:
            blender_exe = require_blender(DEFAULT_BLENDER_EXE)
        except FileNotFoundError as error:
            self.skipTest(str(error))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Outer radius 0.220 - 0.035 = 0.185 => 15 mm inside InnerShell (0.200)
            penetrating = self._run_case(blender_exe, root, "penetrating", dent_m=0.035)
            self.assertFalse(penetrating["passed"])
            self.assertGreaterEqual(penetrating["overall_peak_mm"], 12.0)
            pair = penetrating["poses"]["rest"]["pairs"]["OuterShell:InnerShell"]
            self.assertGreater(pair["triangle_pairs"], 0)
            self.assertGreater(len(pair["worst"]), 0)

            clean = self._run_case(blender_exe, root, "clean", dent_m=0.0)
            self.assertTrue(clean["passed"])
            self.assertEqual(clean["overall_peak_mm"], 0.0)
            clean_pair = clean["poses"]["rest"]["pairs"]["OuterShell:InnerShell"]
            self.assertEqual(clean_pair["triangle_pairs"], 0)


if __name__ == "__main__":
    unittest.main()
