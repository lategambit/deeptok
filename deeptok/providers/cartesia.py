"""Cartesia Sonic, https://docs.cartesia.ai/api-reference/tts/sse

Only the streaming endpoints return word times, and they send raw PCM, which is packed into a WAV here.
<break> makes pauses. Sonic has no emphasis, so the stars are dropped.
"""
from __future__ import annotations

import json
import urllib.parse

from .. import net
from ..audio import pcm_to_wav
from ..env import require_key
from ..markup import count_characters, plain, translate
from .base import Speech, b64, spoken, voice_id, words_from_lists

NAME, PAID, KEY = "cartesia", True, "CARTESIA_API_KEY"
HOST = "api.cartesia.ai"
API_VERSION = "2026-08-14"
DEFAULTS = {"voice_id": "", "model": "sonic-3.6", "sample_rate": 44100, "speed": None, "pause_ms": 400}


def _headers() -> dict[str, str]:
    return {"Cartesia-Version": API_VERSION, "Authorization": f"Bearer {require_key(KEY, NAME)}"}


def provider_text(text: str, voice: dict) -> str:
    return translate(spoken(text, voice), language=voice["language"], emphasis=plain,
                     pause=lambda _n, _before: f' <break time="{int(voice["pause_ms"])}ms"/>')


def request(text: str, voice: dict) -> net.Request:
    data: dict = {
        "model_id": voice["model"], "transcript": provider_text(text, voice),
        "voice": {"id": voice_id(voice)}, "language": voice["language"],
        "output_format": {"container": "raw", "encoding": "pcm_s16le",
                          "sample_rate": int(voice["sample_rate"])},
        "add_timestamps": True,
    }
    if voice["speed"] is not None:
        data["generation_config"] = {"speed": voice["speed"]}
    r = net.json_request("POST", f"https://{HOST}/tts/sse", _headers(), data, voice.get("timeout", 120))
    r.headers["Accept"] = "text/event-stream"
    return r


def read_events(body: bytes) -> tuple[bytes, list[dict]]:
    """Each event is a line "data: {json}"; an empty line separates events."""
    pcm = bytearray()
    words, starts, ends = [], [], []
    for block in body.decode("utf-8").replace("\r\n", "\n").split("\n\n"):
        lines = [line[5:].lstrip() for line in block.split("\n") if line.startswith("data:")]
        if not lines:
            continue
        event = json.loads("\n".join(lines))
        kind = event.get("type")
        if kind == "chunk" and event.get("data"):
            pcm += b64(event["data"])
        elif kind == "timestamps" and event.get("word_timestamps"):
            times = event["word_timestamps"]
            words += times.get("words", [])
            starts += times.get("start", [])
            ends += times.get("end", [])
        elif kind == "error":
            raise net.SpeechError(f"{NAME}: {event.get('title', '')}: {event.get('message', '')}",
                                  event.get("status_code"))
        elif kind == "done":
            break
    return bytes(pcm), words_from_lists(words, starts, ends)


def synthesize(text: str, voice: dict, before: str = "", after: str = "") -> Speech:
    """This endpoint has no place for the neighbouring sentences."""
    r = request(text, voice)
    pcm, words = read_events(net.check(net.send(r), NAME, KEY).body)
    if not pcm:
        raise net.SpeechError(f"{NAME}: the answer contains no audio")
    sent = r.json()["transcript"]
    return Speech(pcm_to_wav(pcm, int(voice["sample_rate"])), words or None, count_characters(sent), sent)


def list_voices(voice: dict, language: str) -> list[dict]:
    query = urllib.parse.urlencode({"language": language, "limit": 100})
    r = net.json_request("GET", f"https://{HOST}/voices?{query}", _headers(), None, 30)
    data = net.check(net.send(r), NAME, KEY).json()
    return [{"id": v["id"], "name": v.get("name", ""), "gender": v.get("gender") or ""}
            for v in data.get("data", [])]
