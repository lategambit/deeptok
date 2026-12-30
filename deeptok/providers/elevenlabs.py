"""ElevenLabs, https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps

The answer contains the time of every character. Eleven v4 has no SSML: capital letters add emphasis,
"…" makes a pause, and text between two slashes is read as IPA. Older models (eleven_flash_v2_5,
eleven_multilingual_v2) understand <break>; set "pause": "break" for them.
The key needs the permissions "Text to Speech" and "Voices: Read".
"""
from __future__ import annotations

import urllib.parse

from .. import DeeptokError, net
from ..audio import pcm_to_wav
from ..env import require_key
from ..markup import comma_pause, count_characters, plain, translate, upper, without_slashes
from .base import Speech, b64, check_length, spoken, voice_id, words_from_characters

NAME, PAID, KEY = "elevenlabs", True, "ELEVENLABS_API_KEY"
HOST = "api.elevenlabs.io"
MAX_CHARACTERS = 10000
DEFAULTS = {
    "voice_id": "", "model": "eleven_v4", "format": "mp3_44100_128", "speed": None,
    "stability": 0.5, "similarity_boost": 0.75, "seed": None,
    "emphasis": True, "pause": "ellipsis", "pause_ms": 400,
}


def _headers() -> dict[str, str]:
    return {"xi-api-key": require_key(KEY, NAME)}


def _pause(voice: dict):
    kind = voice["pause"]
    if kind == "ellipsis":
        return lambda _n, _before: " …"
    if kind == "break":
        return lambda _n, _before: f' <break time="{min(voice["pause_ms"], 3000) / 1000:.1f}s" />'
    if kind == "comma":
        return lambda _n, before: comma_pause(before)
    raise DeeptokError(f"{NAME}: unknown pause {kind!r} (ellipsis, break, comma)")


def provider_text(text: str, voice: dict) -> str:
    return translate(spoken(text, voice), language=voice["language"],
                     emphasis=upper if voice["emphasis"] else plain,
                     pause=_pause(voice), slashes=without_slashes(voice["language"]))


def request(text: str, voice: dict, before: str = "", after: str = "") -> net.Request:
    sent = provider_text(text, voice)
    check_length(len(sent), MAX_CHARACTERS, NAME)
    options = {"stability": voice["stability"], "similarity_boost": voice["similarity_boost"]}
    if voice["speed"] is not None:
        options["speed"] = voice["speed"]
    data: dict = {"text": sent, "model_id": voice["model"], "language_code": voice["language"],
                  "voice_settings": options}
    if voice["seed"] is not None:
        data["seed"] = voice["seed"]
    # The neighbouring sentences help the voice to find the right intonation.
    if before:
        data["previous_text"] = provider_text(before, voice)
    if after:
        data["next_text"] = provider_text(after, voice)
    url = (f"https://{HOST}/v1/text-to-speech/{urllib.parse.quote(voice_id(voice), safe='')}"
           f"/with-timestamps?output_format={urllib.parse.quote(voice['format'])}")
    return net.json_request("POST", url, _headers(), data, voice.get("timeout", 120))


def synthesize(text: str, voice: dict, before: str = "", after: str = "") -> Speech:
    r = request(text, voice, before, after)
    data = net.check(net.send(r), NAME, KEY).json()
    audio = b64(data["audio_base64"])
    kind, rate = voice["format"].split("_")[:2]
    if kind == "pcm":
        audio = pcm_to_wav(audio, int(rate))
    times = data.get("alignment") or {}
    words = None
    if times.get("characters"):
        words = words_from_characters(times["characters"], times["character_start_times_seconds"],
                                      times["character_end_times_seconds"])
    sent = r.json()["text"]
    return Speech(audio, words, count_characters(sent), sent)


def list_voices(voice: dict, language: str) -> list[dict]:
    query = urllib.parse.urlencode({"language": language, "page_size": 50})
    r = net.json_request("GET", f"https://{HOST}/v2/voices?{query}", _headers(), None, 30)
    data = net.check(net.send(r), NAME, KEY).json()
    return [{"id": v["voice_id"], "name": v.get("name", ""),
             "gender": (v.get("labels") or {}).get("gender", "")} for v in data.get("voices", [])]
