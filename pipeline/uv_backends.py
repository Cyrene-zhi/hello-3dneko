"""Production UV backend settings and Blender capability detection."""

from dataclasses import dataclass
import math
from pathlib import Path
import subprocess

from .config import REPO_ROOT, require_blender


XATLAS_VERSION = "0.0.11"
XATLAS_PADDING = 2
DEFAULT_TEXELS_PER_UNIT = 512.0
XATLAS_SCRIPT = REPO_ROOT / "blender_scripts" / "xatlas_uv.py"


@dataclass(frozen=True)
class XAtlasProfile:
    resolution: int
    texels_per_unit: float = DEFAULT_TEXELS_PER_UNIT

    def __post_init__(self):
        if self.resolution not in (1024, 2048):
            raise ValueError("xatlas requires a 1024 or 2048 pixel atlas and bake")
        if not math.isfinite(self.texels_per_unit) or self.texels_per_unit <= 0:
            raise ValueError("xatlas texels per world unit must be finite and positive")


def xatlas_available(blender_exe: str) -> bool:
    try:
        process = subprocess.run(
            [require_blender(blender_exe), "-b", "--factory-startup", "--python-exit-code", "1",
             "--python", str(XATLAS_SCRIPT), "--", "--probe"],
            capture_output=True, check=False, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return process.returncode == 0 and f"xatlas {XATLAS_VERSION} ready".encode() in process.stdout
