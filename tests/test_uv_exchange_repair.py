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

BUILD_FIXTURE_CODE = r"""
import sys
from pathlib import Path
import bpy
import numpy as np

out_path = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)

mesh = bpy.data.meshes.new("PatchTestMesh")
verts = [
    (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0),
    (1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.0, 0.0), (1.0, 1.0, 0.0),
]
faces = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]
mesh.from_pydata(verts, [], faces)
uv_layer = mesh.uv_layers.new(name="UVMap")
# Intentionally overlap face 2 on top of face 0 inside [0.05..0.35], leaving >70% atlas vacant.
uv_coords = [
    (0.05, 0.05), (0.35, 0.05), (0.35, 0.35),
    (0.05, 0.05), (0.35, 0.35), (0.05, 0.35),
    (0.08, 0.08), (0.32, 0.08), (0.32, 0.32),
    (0.45, 0.05), (0.75, 0.35), (0.45, 0.35),
]
for i, uv in enumerate(uv_coords):
    uv_layer.data[i].uv = uv

obj = bpy.data.objects.new("PatchTestMesh", mesh)
bpy.context.scene.collection.objects.link(obj)

img = bpy.data.images.new("GradientAtlas", 256, 256, alpha=True)
y, x = np.mgrid[0:256, 0:256].astype(np.float32) / 255.0
pixels = np.stack([x, y, np.full_like(x, 0.5), np.ones_like(x)], axis=-1)
img.pixels.foreach_set(pixels.ravel())
img.pack()

mat = bpy.data.materials.new("PatchMat")
mat.use_nodes = True
nodes = mat.node_tree.nodes
links = mat.node_tree.links
bsdf = nodes.get("Principled BSDF")
tex = nodes.new("ShaderNodeTexImage")
tex.image = img
links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
mesh.materials.append(mat)

bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(out_path))
"""


class UvExchangeRepairTests(unittest.TestCase):
    def test_cli_plans_exchange_repair_without_blender_or_writes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "untouched"
            args = [sys.executable, str(CLI), "uv-bake", "--low", "source.blend", "--out", str(out), "--dry-run"]
            proc = subprocess.run([*args, "--repair-uv-exchange"], check=True, capture_output=True, text=True)
            plan = json.loads(proc.stdout)
            self.assertEqual(plan["mode"], "uv_exchange_repair")
            self.assertEqual(plan["status"], "dry_run")
            self.assertFalse(out.exists())
            proc = subprocess.run(args, check=False, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("--high is required", proc.stdout)

    def test_headless_blender_repairs_overlapping_uv_and_patches_atlas(self) -> None:
        try:
            blender_exe = require_blender(DEFAULT_BLENDER_EXE)
        except FileNotFoundError as error:
            self.skipTest(str(error))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture_py = root / "make_fixture.py"
            fixture_py.write_text(BUILD_FIXTURE_CODE, encoding="utf-8")
            src_blend = root / "overlap.blend"
            out_dir = root / "repaired"
            out_blend = out_dir / "overlap_uv_exchange_repaired.blend"
            report_json = out_dir / "uv_exchange_repair_report.json"

            subprocess.run(
                [str(blender_exe), "-b", "--python-exit-code", "1", "--python", str(fixture_py), "--", str(src_blend)],
                check=True,
                capture_output=True,
                text=True,
            )
            original = src_blend.read_bytes()
            proc = subprocess.run(
                [sys.executable, str(CLI), "uv-bake", "--repair-uv-exchange",
                 "--low", str(src_blend), "--out", str(out_dir)],
                check=False, capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            self.assertEqual(json.loads(proc.stdout)["status"], "delivered")
            self.assertEqual(src_blend.read_bytes(), original)
            self.assertTrue(out_blend.is_file(), proc.stdout + proc.stderr)
            report = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertGreaterEqual(report["before"]["uv_overlapping_tri_pairs"], 1)
            self.assertEqual(report["after"]["uv_overlapping_tri_pairs"], 0)
            self.assertEqual(report["after"]["uv_zero_area_tris"], 0)
            self.assertGreaterEqual(report["relocated_triangles"], 1)
            self.assertEqual(report["patched_textures"], 1)


if __name__ == "__main__":
    unittest.main()
