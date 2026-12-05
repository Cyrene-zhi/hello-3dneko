from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from pipeline.config import DEFAULT_BLENDER_EXE

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKER = REPO_ROOT / "blender_scripts" / "uv_exchange_repair.py"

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
    def test_headless_blender_repairs_overlapping_uv_and_patches_atlas(self) -> None:
        blender_exe = Path(DEFAULT_BLENDER_EXE)
        if not blender_exe.is_file():
            self.skipTest("Blender executable not available for headless integration test")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture_py = root / "make_fixture.py"
            fixture_py.write_text(BUILD_FIXTURE_CODE, encoding="utf-8")
            src_blend = root / "overlap.blend"
            out_blend = root / "repaired.blend"
            report_json = root / "report.json"

            subprocess.run(
                [str(blender_exe), "-b", "--python-exit-code", "1", "--python", str(fixture_py), "--", str(src_blend)],
                check=True,
                capture_output=True,
                text=True,
            )
            proc = subprocess.run(
                [
                    str(blender_exe), "-b", "--python-exit-code", "1",
                    "--python", str(WORKER), "--",
                    "--input", str(src_blend),
                    "--out", str(out_blend),
                    "--cell-size", "32",
                    "--padding", "4",
                    "--report-json", str(report_json),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            self.assertTrue(out_blend.is_file(), proc.stdout + proc.stderr)
            report = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertGreaterEqual(report["before"]["uv_overlapping_tri_pairs"], 1)
            self.assertEqual(report["after"]["uv_overlapping_tri_pairs"], 0)
            self.assertEqual(report["after"]["uv_zero_area_tris"], 0)
            self.assertGreaterEqual(report["relocated_triangles"], 1)
            self.assertEqual(report["patched_textures"], 1)


if __name__ == "__main__":
    unittest.main()
