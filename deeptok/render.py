"""Layout check and rendering with the HyperFrames command line (https://github.com/heygen-com/hyperframes)."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import DeeptokError, compose, downloads, programs

# package.json and package-lock.json pin HyperFrames and every package below it, with checksums.
LOCK = Path(__file__).resolve().parent / "assets" / "hyperframes"


def _command(*args: str) -> list[str]:
    """HyperFrames is installed once in our own folder and started from there. npx would prefer a copy
    inside the video folder, and that folder may come from somebody else."""
    lock = (LOCK / "package-lock.json").read_bytes().replace(b"\r\n", b"\n")
    home = downloads.cache_dir() / f"hyperframes-{hashlib.sha256(lock).hexdigest()[:12]}"
    package = home / "node_modules" / "hyperframes"
    done = home / "installed"
    if not done.is_file():
        home.mkdir(parents=True, exist_ok=True)
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(LOCK / name, home / name)
        print(f"Installing HyperFrames in {home} (once) ...")
        # "ci" installs exactly the lock file and stops if a checksum differs. No package may run a script.
        result = subprocess.run([programs.find("npm"), "ci", "--ignore-scripts", "--no-audit", "--no-fund",
                                 "--loglevel=error"], cwd=home, env=programs.environment(), stdin=subprocess.DEVNULL)
        if result.returncode != 0:
            raise DeeptokError("HyperFrames could not be installed. The lines above say why.")
        done.touch()
    entry = json.loads((package / "package.json").read_text(encoding="utf-8"))["bin"]
    return [programs.find("node"), str(package / (entry if isinstance(entry, str) else entry["hyperframes"])), *args]


def _environment() -> dict[str, str]:
    # No usage statistics, and no Chrome that keeps running in the background after a check (CI=1).
    return programs.environment(HYPERFRAMES_NO_TELEMETRY="1", HYPERFRAMES_NO_UPDATE_CHECK="1", CI="1",
                                HYPERFRAMES_NO_OPTIONAL_INSTALL="1", HYPERFRAMES_NO_AUTO_INSTALL="1",
                                HYPERFRAMES_BROWSER_PATH=downloads.chrome(),
                                HYPERFRAMES_FFMPEG_PATH=programs.find("ffmpeg"),
                                HYPERFRAMES_FFPROBE_PATH=programs.find("ffprobe"))


@contextmanager
def _workspace(folder: Path):
    """A fresh temporary folder with nothing but the generated files. HyperFrames reads settings such as
    .env from the folder it runs in, and a video folder may come from somebody else."""
    if not (folder / "index.html").is_file():
        raise DeeptokError("There is no video project yet. Run `python -m deeptok compose` first.")
    with tempfile.TemporaryDirectory(prefix="deeptok-", ignore_cleanup_errors=True) as name:
        work = Path(name)
        for pattern in ("index.html", "compositions/*.html", "assets/voice.m4a"):
            for file in folder.glob(pattern):
                target = work / file.relative_to(folder)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
        shutil.copytree(compose.ASSETS / "fonts", work / "assets" / "fonts")
        shutil.copyfile(downloads.fetch(downloads.GSAP, downloads.cache_dir()), work / "assets" / "gsap.min.js")
        yield work


def summarise(report: dict) -> dict:
    """Errors and the number of warnings from the long JSON report of `hyperframes check`."""
    sections = [part for part in report.values() if isinstance(part, dict) and "errorCount" in part]
    errors = [f"{f.get('sourceFile') or '?'}: {f.get('message') or f.get('code')}"
              for part in sections for f in part.get("findings") or [] if f.get("severity") == "error"]
    count = sum(part.get("errorCount", 0) for part in sections)
    return {"ok": bool(report.get("ok")) and count == 0, "errors": errors,
            "warnings": sum(part.get("warningCount", 0) for part in sections)}


def check(folder: Path, timeout: float = 600) -> dict:
    with _workspace(folder) as work:
        result = subprocess.run(_command("check", "--json"), cwd=work, env=_environment(),
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout)
    start = result.stdout.find("{")
    try:
        report = json.loads(result.stdout[start:]) if start >= 0 else None
    except json.JSONDecodeError:
        report = None
    if report is None:
        tail = "\n".join((result.stderr or result.stdout).strip().splitlines()[-8:])
        raise DeeptokError(f"The layout check did not run:\n{tail}")
    return summarise(report)


def render(folder: Path, output: Path, quality: str = "looks", workers: str = "auto") -> None:
    with _workspace(folder) as work:
        finished = work / "video.mp4"
        result = subprocess.run(_command("render", "--output", finished.name, "--quality", quality, "--workers", workers),
                                cwd=work, env=_environment(), stdin=subprocess.DEVNULL)
        if result.returncode != 0 or not finished.is_file():
            raise DeeptokError("Rendering failed. The lines above say why.")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(finished, output)
