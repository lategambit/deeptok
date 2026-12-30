"""Inworld TTS-2, https://docs.inworld.ai/api-reference/ttsAPI/texttospeech/synthesize-speech

The answer contains the time of every word. Capital letters add emphasis, <break> makes pauses (at most
20 per request), and text between two slashes is read as IPA. INWORLD_API_KEY is the Base64 string from
the Inworld portal, used as it is.
"""
from __future__ import annotations

import urllib.parse

from .. import net
from ..env import require_key
from ..markup import comma_pause, count_characters, plain, translate, upper, without_slashes
from .base import Speech, b64, check_length, spoken, voice_id, words_from_lists

NAME, PAID, KEY = "inworld", True, "INWORLD_API_KEY"
HOST = "api.inworld.ai"
MAX_PAUSES = 20            # the service ignores further <break> tags
MAX_CHARACTERS = 2000      # UTF-16 units per request; the context has the same limit
DEFAULTS = {
    "voice_id": "", "model": "inworld-tts-2", "sample_rate": 44100, "bitrate": 128000, "speed": None,
    "delivery": "BALANCED", "instruction": "", "emphasis": True, "pause_ms": 400,
}


def _headers() -> dict[str, str]:
    return {"Authorization": f"Basic {require_key(KEY, NAME)}"}


def _utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _translate(text: str, voice: dict, pause) -> str:
    return translate(spoken(text, voice), language=voice["language"],
                     emphasis=upper if voice["emphasis"] else plain, pause=pause,
                     slashes=without_slashes(voice["language"]))


def provider_text(text: str, voice: dict) -> str:
    ms = min(int(voice["pause_ms"]), 10000)
    sent = _translate(text, voice, lambda number, before: f' <break time="{ms}ms" />'
                      if number < MAX_PAUSES else comma_pause(before))
    instruction = voice["instruction"].strip()          # e.g. "[speak calmly]", English only
    return f"{instruction} {sent}" if instruction else sent


def context(before: str, voice: dict) -> str:
    """The text before, without tags, cut to the last 2,000 characters at a word boundary."""
    text = _translate(before, voice, lambda _n, b: comma_pause(b))
    if _utf16(text) <= MAX_CHARACTERS:
        return text
    while _utf16(text) > MAX_CHARACTERS:
        text = text[_utf16(text) - MAX_CHARACTERS:]
    return text.split(" ", 1)[-1]


def request(text: str, voice: dict, before: str = "") -> net.Request:
    sent = provider_text(text, voice)
    check_length(_utf16(sent), MAX_CHARACTERS, NAME)
    audio = {"audioEncoding": "MP3", "sampleRateHertz": int(voice["sample_rate"]),
             "bitRate": int(voice["bitrate"])}
    if voice["speed"] is not None:
        audio["speakingRate"] = voice["speed"]
    data = {"text": sent, "voiceId": voice_id(voice), "modelId": voice["model"], "audioConfig": audio,
            "timestampType": "WORD", "deliveryMode": voice["delivery"], "language": voice["language"]}
    if before:
        data["synthesisContext"] = {"previousRequests": [{"text": context(before, voice)}]}
    return net.json_request("POST", f"https://{HOST}/tts/v1/voice", _headers(), data,
                            voice.get("timeout", 120))


def synthesize(text: str, voice: dict, before: str = "", after: str = "") -> Speech:
    """The service has no place for the text after."""
    r = request(text, voice, before)
    data = net.check(net.send(r), NAME, KEY).json()
    times = (data.get("timestampInfo") or {}).get("wordAlignment") or {}
    words = None
    if times.get("words"):
        words = words_from_lists(times["words"], times["wordStartTimeSeconds"], times["wordEndTimeSeconds"])
    sent = r.json()["text"]
    charged = (data.get("usage") or {}).get("processedCharactersCount") or count_characters(sent)
    return Speech(b64(data["audioContent"]), words, int(charged), sent)


def list_voices(voice: dict, language: str) -> list[dict]:
    query = urllib.parse.urlencode({"languages": language})
    r = net.json_request("GET", f"https://{HOST}/voices/v1/voices?{query}", _headers(), None, 30)
    data = net.check(net.send(r), NAME, KEY).json()
    return [{"id": v["voiceId"], "name": v.get("displayName", ""),
             "gender": str(v.get("gender", "")).lower()} for v in data.get("voices", [])]
