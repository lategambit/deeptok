"""Small audio helpers: WAV, MP3 header, FFmpeg."""
from __future__ import annotations

import io
import subprocess
import wave

from . import DeeptokError, programs

RATE = 44100          # sample rate of the finished voice track (mono, 16 bit)


def ffmpeg(*args: str, stdin: bytes | None = None, timeout: float = 300.0) -> subprocess.CompletedProcess:
    result = subprocess.run([programs.find("ffmpeg"), "-hide_banner", "-nostats", *args], input=stdin or b"",
                            capture_output=True, timeout=timeout, env=programs.environment())
    if result.returncode != 0:
        tail = "\n".join(result.stderr.decode(errors="replace").strip().splitlines()[-4:])
        raise DeeptokError(f"FFmpeg failed: {tail}")
    return result


def to_pcm(audio: bytes) -> bytes:
    """Any audio file -> raw 16-bit mono PCM at RATE."""
    return ffmpeg("-v", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-ar", str(RATE), "pipe:1",
                  stdin=audio).stdout


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buffer.getvalue()


def silence(seconds: float) -> bytes:
    return b"\x00\x00" * int(round(seconds * RATE))


def seconds(pcm: bytes) -> float:
    return len(pcm) / 2 / RATE
