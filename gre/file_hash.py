# SPDX-License-Identifier: Apache-2.0
"""Streaming SHA-256 for asset files on Python 3.10 and newer."""

import hashlib
from pathlib import Path


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
