"""Load the optional Blender-worker library for numerical hot loops."""

import ctypes
import sys
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def native_library():
    if sys.platform == "win32":
        filename = "hotloop_kernels.dll"
    elif sys.platform == "darwin":
        filename = "libhotloop_kernels.dylib"
    else:
        filename = "libhotloop_kernels.so"
    path = Path(__file__).resolve().parent / "build" / filename
    return ctypes.CDLL(str(path)) if path.is_file() else None
