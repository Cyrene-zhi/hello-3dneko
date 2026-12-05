from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pipeline.vrm_spring_bone import inject_vrm_spring_bones, inspect_vrm_spring_bones

REPO_ROOT = Path(__file__).resolve().parents[1]


def _build_minimal_rigged_glb(path: Path, *, with_zero_tangent: bool = True) -> None:
    # 3 vertices: positions (VEC3), normals (VEC3), tangents (VEC4 with one zero-length entry)
    positions = struct.pack("<9f", 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    normals = struct.pack("<9f", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0)
    t0 = (0.0, 0.0, 0.0, 1.0) if with_zero_tangent else (1.0, 0.0, 0.0, 1.0)
    tangents = struct.pack("<12f", *t0, 1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0)
    binary = bytearray(positions + normals + tangents)
    binary.extend(b"\x00" * (-len(binary) % 4))

    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
            {"buffer": 0, "byteOffset": len(positions), "byteLength": len(normals), "target": 34962},
            {"buffer": 0, "byteOffset": len(positions) + len(normals), "byteLength": len(tangents), "target": 34962},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": 3, "type": "VEC4"},
        ],
        "meshes": [
            {
                "name": "SampleMesh",
                "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2}}],
            }
        ],
        "nodes": [
            {"name": "Chest", "children": [1]},
            {"name": "Head", "children": [2, 5]},
            {"name": "Strand_01", "children": [3]},
            {"name": "Strand_02", "children": [4]},
            {"name": "Strand_03"},
            {"name": "MeshNode", "mesh": 0},
        ],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    meta = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    meta += b" " * (-len(meta) % 4)
    chunks = struct.pack("<I4s", len(meta), b"JSON") + meta + struct.pack("<I4s", len(binary), b"BIN\0") + binary
    header = struct.pack("<4sII", b"glTF", 2, 12 + len(chunks))
    path.write_bytes(header + chunks)


class VrmSpringBoneTests(unittest.TestCase):
    def test_inject_inspect_and_tangent_repair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            glb = root / "sample.glb"
            out_glb = root / "sample_spring.glb"
            _build_minimal_rigged_glb(glb, with_zero_tangent=True)

            before = inspect_vrm_spring_bones(glb)
            self.assertFalse(before["has_vrmc_spring_bone"])
            self.assertEqual(before["chain_count"], 0)

            spec = {
                "colliders": [
                    {"node": "Head", "shape": {"sphere": {"offset": [0.0, 0.1, 0.0], "radius": 0.08}}},
                    {"node": "Chest", "shape": {"capsule": {"offset": [0.0, 0.0, 0.0], "tail": [0.0, 0.2, 0.0], "radius": 0.06}}},
                ],
                "colliderGroups": [{"name": "UpperBody", "colliders": [0, 1]}],
                "springs": [
                    {
                        "name": "StrandChain",
                        "center": "Chest",
                        "parent": "Head",
                        "bones": ["Strand_01", "Strand_02", "Strand_03"],
                        "hitRadius": 0.012,
                        "stiffness": 1.2,
                        "stiffnessStep": -0.1,
                        "gravityPower": 0.08,
                        "dragForce": 0.45,
                        "colliderGroups": [0],
                    }
                ],
            }
            rep = inject_vrm_spring_bones(glb, spec, out_path=out_glb, repair_tangents=True)
            self.assertTrue(rep["has_vrmc_spring_bone"])
            self.assertEqual(rep["spec_version"], "1.0")
            self.assertEqual(rep["chain_count"], 1)
            self.assertEqual(rep["joint_count"], 3)
            self.assertEqual(rep["collider_count"], 2)
            self.assertEqual(rep["zero_tangents_repaired"], 1)
            self.assertEqual(rep["spring_chains"]["StrandChain"], ["Strand_01", "Strand_02", "Strand_03"])

            # Verify CLI inspect-only works cleanly
            proc = subprocess.run(
                [sys.executable, str(REPO_ROOT / "run_pipeline.py"), "pack-spring-bone", "--input", str(out_glb), "--inspect-only"],
                capture_output=True,
                text=True,
                check=True,
            )
            cli_out = json.loads(proc.stdout)
            self.assertTrue(cli_out["has_vrmc_spring_bone"])
            self.assertEqual(cli_out["joint_count"], 3)

    def test_broken_hierarchy_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            glb = Path(td) / "bad.glb"
            _build_minimal_rigged_glb(glb, with_zero_tangent=False)
            bad_spec = {
                "springs": [
                    {"name": "Broken", "bones": ["Strand_01", "Strand_03"]}
                ]
            }
            with self.assertRaises(ValueError):
                inject_vrm_spring_bones(glb, bad_spec)


if __name__ == "__main__":
    unittest.main()
