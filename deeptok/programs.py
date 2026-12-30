"""Finds other programs and prepares their environment.

Windows also looks for programs in the current folder. A video folder from somebody else could contain
its own ffmpeg.exe, so only absolute folders from PATH count, and never the current folder.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import DeeptokError
from .env import KEY_VARIABLES

HELP = {
    "ffmpeg": "Install FFmpeg (https://ffmpeg.org/download.html)",
    "ffprobe": "It is part of FFmpeg (https://ffmpeg.org/download.html)",
    "node": "Install Node.js 22.19 or later (https://nodejs.org/)",
    "npm": "It is part of Node.js (https://nodejs.org/)",
}


def safe_path() -> str:
    here = Path.cwd().resolve()
    return os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                           if os.path.isabs(p) and Path(p).resolve() != here)


def find(name: str) -> str:
    # With a folder in front of the name, shutil.which looks nowhere else.
    for folder in safe_path().split(os.pathsep):
        found = shutil.which(os.path.join(folder, name)) if folder else None
        if found:
            return found
    raise DeeptokError(f"{name} was not found. {HELP[name]} and open a new terminal.")


def environment(**extra: str) -> dict[str, str]:
    """The environment for other programs: a clean PATH and no API keys."""
    inherited = {k: v for k, v in os.environ.items() if k.upper() not in (*KEY_VARIABLES, "PATH")}
    return {**inherited, "PATH": safe_path(), "NoDefaultCurrentDirectoryInExePath": "1", **extra}
