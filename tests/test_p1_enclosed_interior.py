"""Blender integration tests for conservative enclosed-interior cleanup."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from pipeline.config import DEFAULT_BLENDER_EXE, REPO_ROOT, require_blender


class EnclosedInteriorTests(unittest.TestCase):
    def test_paired_inner_shell_debris_thin_lining_and_opening(self):
        try:
            blender = require_blender(DEFAULT_BLENDER_EXE)
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        script = Path(REPO_ROOT) / "tests" / "interior_cull_fixtures.py"
        with TemporaryDirectory() as temp:
            run = subprocess.run(
                [blender, "-b", "--python-exit-code", "1", "--python", str(script), "--", "run_contracts", temp],
                capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False,
            )
            self.assertEqual(run.returncode, 0, run.stdout[-2000:] + run.stderr[-2000:])
