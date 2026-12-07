"""Keep numerical decisions and pixel IDs stable in Blender's hot paths."""

import subprocess
import unittest
from pathlib import Path

from pipeline.config import DEFAULT_BLENDER_EXE, REPO_ROOT, require_blender


class HotLoopParityTests(unittest.TestCase):
    def test_uv_clip_pins_welds_and_face_ids(self):
        try:
            blender = require_blender(DEFAULT_BLENDER_EXE)
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        fixture = Path(REPO_ROOT) / "tests" / "p2_hotloop_checks.py"
        run = subprocess.run(
            [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(fixture)],
            capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout[-2000:] + run.stderr[-4000:])
