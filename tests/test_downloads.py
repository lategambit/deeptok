"""Manipulated files must never be used."""
import dataclasses
import hashlib
import http.client
import io
import json
import re
import zipfile

import pytest
from conftest import ROOT, settings

from deeptok import DeeptokError, downloads, listen
from deeptok.downloads import Download, fetch
from deeptok.providers import piper

GOOD = b"good file"
ITEM = Download("https://example.org/a/file.bin", hashlib.sha256(GOOD).hexdigest(), len(GOOD))


@pytest.fixture
def server(monkeypatch):
    """serve(content) answers every download with this content and records the addresses."""
    urls = []

    def serve(content):
        monkeypatch.setattr("urllib.request.urlopen", lambda url, **_: urls.append(url) or io.BytesIO(content))
        return urls
    return serve


def test_good_file_is_downloaded_once(server, tmp_path):
    urls = server(GOOD)
    assert fetch(ITEM, tmp_path).read_bytes() == fetch(ITEM, tmp_path).read_bytes() == GOOD
    assert urls == [ITEM.url]


@pytest.mark.parametrize("content", [b"evil file", b"", b"good", GOOD + b" and more", b"x" * 5_000_000])
def test_manipulated_download_is_refused_and_deleted(server, tmp_path, content):
    server(content)
    with pytest.raises(DeeptokError, match="checksum .* does not match"):
        fetch(ITEM, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_file_swapped_in_the_cache_is_refused(tmp_path):
    (tmp_path / "file.bin").write_bytes(b"evil file")
    with pytest.raises(DeeptokError, match="was changed or damaged"):
        fetch(ITEM, tmp_path)


@pytest.mark.parametrize("error", [OSError, http.client.BadStatusLine])
def test_network_error_is_explained(monkeypatch, tmp_path, error):
    def fail(*_, **__):
        raise error("no route")
    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(DeeptokError, match="Could not download.*no route"):
        fetch(ITEM, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_every_download_is_pinned():
    items = [downloads.GSAP, *downloads.WHISPER_SMALL, *downloads.CHROME.values(), *(i for v in downloads.PIPER.values() for i in v)]
    for item in items:
        assert item.url.startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", item.sha256) and item.size > 0
        assert "/main/" not in item.url and "latest" not in item.url
    assert set(piper.VOICES.values()) == set(downloads.PIPER)


def test_packages_are_pinned():
    lock = json.loads((ROOT / "deeptok" / "assets" / "hyperframes" / "package-lock.json").read_text(encoding="utf-8"))
    for name, package in lock["packages"].items():
        if name:
            assert package["integrity"].startswith("sha512-"), name
            assert package["resolved"].startswith("https://registry.npmjs.org/"), name
    for file in ROOT.glob("requirements*.txt"):
        text = file.read_text(encoding="utf-8")
        packages = re.split(r"\n(?=\S)", re.sub(r"(?m)^\s*#.*\n", "", text).strip())
        assert "--only-binary :all:" in packages.pop(0)         # nothing is built with unpinned tools
        assert packages and all("==" in p and "--hash=sha256:" in p for p in packages), file


def test_manipulated_chrome_is_not_unpacked(server, tmp_path, monkeypatch):
    monkeypatch.delenv("HYPERFRAMES_BROWSER_PATH", raising=False)
    monkeypatch.setattr(downloads, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(downloads, "_chrome_platform", lambda: "win64")
    server(b"evil")
    with pytest.raises(DeeptokError, match="checksum"):
        downloads.chrome()
    assert list(tmp_path.iterdir()) == []


def test_chrome_is_unpacked_with_its_flags(server, tmp_path, monkeypatch):
    monkeypatch.delenv("HYPERFRAMES_BROWSER_PATH", raising=False)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        entry = zipfile.ZipInfo("chrome-headless-shell-linux64/chrome-headless-shell")
        entry.external_attr = 0o755 << 16
        z.writestr(entry, b"program")
    data = archive.getvalue()
    item = dataclasses.replace(downloads.CHROME["linux64"], sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    monkeypatch.setitem(downloads.CHROME, "linux64", item)
    monkeypatch.setattr(downloads, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(downloads, "_chrome_platform", lambda: "linux64")
    urls = server(data)
    assert downloads.chrome() == downloads.chrome()
    with open(downloads.chrome(), "rb") as program:
        assert program.read() == b"program"
    assert len(urls) == 1 and [f.name for f in tmp_path.iterdir()] == [f"chrome-{downloads.CHROME_VERSION}"]


def test_missing_chrome_program_is_explained(tmp_path, monkeypatch):
    monkeypatch.delenv("HYPERFRAMES_BROWSER_PATH", raising=False)
    monkeypatch.setattr(downloads, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(downloads, "_chrome_platform", lambda: "win64")
    (tmp_path / f"chrome-{downloads.CHROME_VERSION}").mkdir()
    with pytest.raises(DeeptokError, match="virus scanner"):
        downloads.chrome()


def test_intel_macs_get_a_clear_message(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr("platform.machine", lambda: "x86_64")
    with pytest.raises(DeeptokError, match="Intel chip are not supported"):
        downloads._chrome_platform()
    monkeypatch.setattr("platform.machine", lambda: "arm64")
    assert downloads._chrome_platform() == "mac-arm64"


def test_unknown_piper_voice_is_not_downloaded(tmp_path, monkeypatch):
    pytest.importorskip("piper")
    monkeypatch.setenv("DEEPTOK_PIPER_DIR", str(tmp_path))
    with pytest.raises(DeeptokError, match="download fr_FR-siwis-medium.onnx"):
        piper.synthesize("Bonjour", settings("piper", voice_id="fr_FR-siwis-medium"))


def test_whisper_takes_no_unknown_model_name(tmp_path):
    pytest.importorskip("faster_whisper")
    with pytest.raises(DeeptokError, match="--model"):
        listen.transcribe(tmp_path / "x.m4a", "en", "somebody/evil-model")
