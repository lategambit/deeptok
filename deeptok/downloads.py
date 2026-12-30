"""Everything Deeptok downloads itself, with a fixed version and a SHA-256 checksum.

If a checksum differs, the file is not used and the program stops. The checksums are part of this repository, so a
manipulated server cannot slip something in. Voices, GSAP and the Whisper model are compared again on every use. Chrome
and HyperFrames are compared before they are unpacked, not afterwards.
"""
from __future__ import annotations

import hashlib
import http.client
import os
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import DeeptokError

_VOICES = "https://huggingface.co/rhasspy/piper-voices/resolve/b35e8d70c72a6e090b48d2886a80bce91d8a9593"
_WHISPER = "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120"
CHROME_VERSION = "159.0.8154.112"            # HyperFrames 0.8.206 would load 152; this one is newer
_CHROME = f"https://storage.googleapis.com/chrome-for-testing-public/{CHROME_VERSION}"


@dataclass(frozen=True)
class Download:
    url: str
    sha256: str
    size: int              # bytes; the download stops when more arrive

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[1]


GSAP = Download("https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js",
                "c174bfce53a729418d57a8ad8625e7247c793a22fef8e2851e3cfa3de9cd8280", 72779)

PIPER = {
    "en_US-ljspeech-medium": (
        Download(f"{_VOICES}/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx",
                 "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22", 63531379),
        Download(f"{_VOICES}/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx.json",
                 "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860", 4972)),
    "de_DE-thorsten-medium": (
        Download(f"{_VOICES}/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx",
                 "fd270eb3d1ebf91d763f8a0f949b1b1bebdfefaea18c3aaf8577dd34536e064f", 63221984),
        Download(f"{_VOICES}/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx.json",
                 "e5bb7410dcbbcc0be6f4544f6bc66612b315ab5cb3099ec44bb46d860bc7cca9", 6455)),
}

WHISPER_SMALL = (
    Download(f"{_WHISPER}/config.json", "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828", 2370),
    Download(f"{_WHISPER}/tokenizer.json", "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab", 2203239),
    Download(f"{_WHISPER}/vocabulary.txt", "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913", 459861),
    Download(f"{_WHISPER}/model.bin", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671", 483546902),
)

CHROME = {
    "win64": Download(f"{_CHROME}/win64/chrome-headless-shell-win64.zip",
                      "7ad3b156ffc0c19e6cb6ecb2767c00b4d97496425d1792688e1a98bed58e8ccd", 130120919),
    "mac-arm64": Download(f"{_CHROME}/mac-arm64/chrome-headless-shell-mac-arm64.zip",
                          "8f64b835cbc04ab0a6f6cf014fcf5b1acd97bc386045e96d5e3d8fddc9714a54", 105866992),
    "linux64": Download(f"{_CHROME}/linux64/chrome-headless-shell-linux64.zip",
                        "698e182d4e1144476a76e1453057a7cd8b4a5532270ff8813942df620b02a802", 131970436),
}


def cache_dir() -> Path:
    return Path.home() / ".cache" / "deeptok"


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(item: Download, folder: Path) -> Path:
    """Returns the checked file and downloads it first if it is missing. The checksum is compared on every
    use, not only after the download."""
    target = folder / item.name
    if target.is_file():
        if sha256(target) == item.sha256:
            return target
        raise DeeptokError(f"{target} was changed or damaged: the checksum does not match. It was not used. "
                           "Delete the file and try again.")
    folder.mkdir(parents=True, exist_ok=True)
    if item.size > 1_000_000:
        print(f"Downloading {item.name} ({item.size / 1e6:.0f} MB, once) to {folder} ...", file=sys.stderr)
    handle, name = tempfile.mkstemp(dir=folder, suffix=".part")
    part = Path(name)
    try:
        digest, received = hashlib.sha256(), 0
        with os.fdopen(handle, "wb") as out, urllib.request.urlopen(item.url, timeout=60) as response:
            while block := response.read(1 << 20):
                received += len(block)
                if received > item.size:
                    break
                digest.update(block)
                out.write(block)
        if received != item.size or digest.hexdigest() != item.sha256:
            raise DeeptokError(f"The checksum of {item.url} does not match. The file was deleted and not used. "
                               "Try again. If it happens again, please report it.")
        os.replace(part, target)
    except (OSError, http.client.HTTPException) as e:
        raise DeeptokError(f"Could not download {item.url}: {e}") from e
    finally:
        part.unlink(missing_ok=True)
    return target


def _chrome_platform() -> str | None:
    import platform
    machine = platform.machine().lower()
    if sys.platform == "win32":
        return "win64"
    if sys.platform == "darwin":
        if machine != "arm64":
            raise DeeptokError("Macs with an Intel chip are not supported: the free voice and the listening check "
                               "need a package that no longer exists for them.")
        return "mac-arm64"
    return "linux64" if machine in ("x86_64", "amd64") else None


def chrome() -> str:
    """The path of the Chrome that renders the video. HYPERFRAMES_BROWSER_PATH selects another one."""
    own = os.environ.get("HYPERFRAMES_BROWSER_PATH", "").strip()
    if own:
        return own
    name = _chrome_platform()
    if name is None:
        raise DeeptokError("There is no ready-made Chrome for this computer. Install Chromium and set the "
                           "environment variable HYPERFRAMES_BROWSER_PATH to its path.")
    home = cache_dir() / f"chrome-{CHROME_VERSION}"
    program = home / f"chrome-headless-shell-{name}" / ("chrome-headless-shell" + (".exe" if name == "win64" else ""))
    if home.exists() and not program.is_file():
        raise DeeptokError(f"{program} is missing. A virus scanner may have removed it. Delete the folder {home} "
                           "and try again; if it disappears again, allow it in the virus scanner.")
    if not program.is_file():
        archive = fetch(CHROME[name], cache_dir())
        cache_dir().mkdir(parents=True, exist_ok=True)
        # Unpack beside the target and rename: an interrupted run leaves no half Chrome behind.
        with tempfile.TemporaryDirectory(dir=cache_dir(), ignore_cleanup_errors=True) as folder:
            new = Path(folder) / "chrome"
            with zipfile.ZipFile(archive) as z:
                z.extractall(new)
                for entry in z.infolist():               # zipfile drops the "executable" flag
                    if entry.external_attr >> 16 & 0o111 and not entry.is_dir():
                        (new / entry.filename).chmod(0o755)
            os.replace(new, home)
        archive.unlink()
    return str(program)
