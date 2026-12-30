"""Azure Speech, https://learn.microsoft.com/azure/ai-services/speech-service/rest-text-to-speech

The REST interface returns no word times; voice.py estimates them from the length of the words.
DragonHD voices understand <break> but no <emphasis>. Set "emphasis": true only for standard neural voices.
A key works only in the region of its Speech resource, and not every region has the HD voices.
"""
from __future__ import annotations

import os
import re
from xml.sax.saxutils import escape, quoteattr

from .. import DeeptokError, net
from ..env import require_key
from ..markup import count_characters, plain, translate
from .base import Speech, spoken, voice_id

NAME, PAID, KEY = "azure", True, "AZURE_SPEECH_KEY"
DEFAULTS = {"voice_id": "", "region": "westeurope", "format": "audio-48khz-192kbitrate-mono-mp3",
            "parameters": "", "emphasis": False, "pause_ms": 400}


def host(voice: dict) -> str:
    region = os.environ.get("AZURE_SPEECH_REGION", "").strip() or voice["region"]
    if not re.fullmatch(r"[a-z0-9]+", region):
        raise DeeptokError(f"{NAME}: invalid region {region!r}")
    return f"{region}.tts.speech.microsoft.com"


def _headers() -> dict[str, str]:
    return {"User-Agent": "deeptok", "Ocp-Apim-Subscription-Key": require_key(KEY, NAME)}


def provider_text(text: str, voice: dict) -> str:
    # Escape first, then add our tags. The other way round, escape() would break the tags.
    emphasis = (lambda w: f'<emphasis level="moderate">{w}</emphasis>') if voice["emphasis"] else plain
    return translate(escape(spoken(text, voice)), language=voice["language"], emphasis=emphasis,
                     pause=lambda _n, _before: f' <break time="{int(voice["pause_ms"])}ms"/>')


def ssml(text: str, voice: dict) -> str:
    name = voice_id(voice)
    # xml:lang is the language of the document; voice ids start with the locale, e.g. en-US-...
    locale = "-".join(name.split("-")[:2]) if name.count("-") >= 2 else voice["language"]
    extra = f" parameters={quoteattr(voice['parameters'])}" if voice["parameters"] else ""
    return (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang={quoteattr(locale)}>'
            f"<voice name={quoteattr(name)}{extra}>{provider_text(text, voice)}</voice></speak>")


def request(text: str, voice: dict) -> net.Request:
    headers = {**_headers(), "Content-Type": "application/ssml+xml",
               "X-Microsoft-OutputFormat": voice["format"]}
    return net.Request("POST", f"https://{host(voice)}/cognitiveservices/v1", headers,
                       ssml(text, voice).encode("utf-8"), voice.get("timeout", 120))


def synthesize(text: str, voice: dict, before: str = "", after: str = "") -> Speech:
    response = net.check(net.send(request(text, voice)), NAME, KEY)
    sent = provider_text(text, voice)
    return Speech(response.body, None, count_characters(sent), sent)


def list_voices(voice: dict, language: str) -> list[dict]:
    r = net.json_request("GET", f"https://{host(voice)}/cognitiveservices/voices/list", _headers(), None, 30)
    data = net.check(net.send(r), NAME, KEY).json()
    return [{"id": v["ShortName"], "name": v.get("DisplayName", ""), "gender": str(v.get("Gender", "")).lower()}
            for v in data if str(v.get("Locale", "")).lower().startswith(language.lower())]
