"""Speaks the script sentence by sentence and writes the time of every word.

Every sentence is one audio file, so its start and end are known exactly. Inside a sentence the word
times come from the service if it measures them. Otherwise the words share the time according to the
length of their spoken form, which is close enough for captions.

Finished sentences are kept in build/cache. After a change only the changed sentences and, for services
that use the surrounding text, their neighbours are spoken (and charged) again.

Output: build/assets/voice.m4a and build/assets/timing.json
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import audio, providers
from .markup import PUNCTUATION, shown_text, split_tokens

LEAD_IN = 0.35          # silence before the first word
GAP_SENTENCE = 0.22     # a breath between two sentences of a scene
GAP_SCENE = 0.40        # between two scenes
FADE_OUT = 0.15         # the end of a sentence recording that belongs to no word


def sentences_with_context(script: dict) -> list[tuple[str, str, str]]:
    flat = [s for scene in script["scenes"] for s in scene["sentences"]]
    return [(s, flat[i - 1] if i else "", flat[i + 1] if i + 1 < len(flat) else "") for i, s in enumerate(flat)]


def spoken_part(script: dict) -> list:
    """What the voice track depends on. compose compares it to notice an outdated track."""
    return [script["language"], *([s["id"], s["sentences"], s["pause_after"]] for s in script["scenes"])]


def word_times(sentence: str, duration: float, measured: list[dict] | None) -> list[tuple[str, float, float]]:
    """(shown word, start, end) in seconds from the start of the sentence."""
    pairs = split_tokens(sentence)
    counts = [len([w for w in spoken.replace("*", "").split() if w.strip(PUNCTUATION)]) for _, spoken in pairs]
    if measured and sum(counts) == len(measured):
        times, position, last = [], 0, 0.0
        for (shown, _), count in zip(pairs, counts):
            group = measured[position:position + count]
            position += count
            start, end = (group[0]["start"], group[-1]["end"]) if group else (last, last)
            times.append((shown, start, min(max(end, start), duration)))
            last = times[-1][2]
        return times
    speech = max(duration - FADE_OUT, min(duration, 0.3))
    weights = [len(spoken.strip(PUNCTUATION + "*")) + 2 for _, spoken in pairs]
    times, cursor = [], 0.0
    for (shown, _), weight in zip(pairs, weights):
        length = speech * weight / sum(weights)
        times.append((shown, cursor, cursor + length))
        cursor += length
    return times


def _speak(module, sentence: str, voice: dict, before: str, after: str, cache: Path) -> tuple[bytes, list | None, int]:
    """(PCM, measured word times, newly charged characters)"""
    key = json.dumps([voice, sentence, before, after], sort_keys=True, ensure_ascii=False)
    stem = cache / hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    pcm_file, meta_file = stem.with_suffix(".pcm"), stem.with_suffix(".json")
    if pcm_file.is_file() and meta_file.is_file():
        try:
            words = json.loads(meta_file.read_text(encoding="utf-8"))["words"]
            word_times(sentence, 1.0, words)
            return pcm_file.read_bytes(), words, 0
        except (ValueError, KeyError, TypeError):
            pass                                       # damaged: speak the sentence again
    speech = module.synthesize(sentence, voice, before, after)
    pcm = audio.to_pcm(speech.audio)
    pcm_file.write_bytes(pcm)
    meta_file.write_text(json.dumps({"words": speech.words}, ensure_ascii=False), encoding="utf-8")
    return pcm, speech.words, speech.characters


def count(script: dict) -> int:
    """Characters of the whole script as the chosen service receives them. Needs no key and no network."""
    from .markup import count_characters
    voice = providers.settings(script["voice"], script["language"])
    module = providers.get(voice["provider"])
    return sum(count_characters(module.provider_text(s, voice)) for s, _, _ in sentences_with_context(script))


def build(script: dict, build_dir: Path, log=print) -> dict:
    voice = providers.settings(script["voice"], script["language"])
    module = providers.get(voice["provider"])
    assets, cache = build_dir / "assets", build_dir / "cache"
    assets.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)

    track = bytearray(audio.silence(LEAD_IN))
    context = iter(sentences_with_context(script))
    charged = 0
    scenes = []
    for number, scene in enumerate(script["scenes"]):
        if number:
            track += audio.silence(GAP_SCENE)
        entry = {"id": scene["id"], "start": round(audio.seconds(track), 3), "sentences": []}
        for index in range(len(scene["sentences"])):
            if index:
                track += audio.silence(GAP_SENTENCE)
            sentence, before, after = next(context)
            # Services without a place for the neighbours get none, so that the cache survives edits.
            uses_context = voice["provider"] in ("elevenlabs", "inworld")
            pcm, measured, new = _speak(module, sentence, voice, before if uses_context else "",
                                        after if voice["provider"] == "elevenlabs" else "", cache)
            charged += new
            start = audio.seconds(track)
            track += pcm
            words = [{"text": text, "start": round(start + a, 3), "end": round(start + b, 3)}
                     for text, a, b in word_times(sentence, audio.seconds(pcm), measured)]
            entry["sentences"].append({"text": shown_text(sentence), "start": round(start, 3),
                                       "end": round(audio.seconds(track), 3), "words": words})
        track += audio.silence(scene["pause_after"])
        entry["pause_after"] = scene["pause_after"]
        entry["end"] = round(audio.seconds(track), 3)
        scenes.append(entry)
        log(f"  {entry['id']:<12} {entry['start']:6.2f} s to {entry['end']:6.2f} s")

    timing = {"provider": voice["provider"], "language": script["language"],
              "duration": round(audio.seconds(track), 3),
              "script": spoken_part(script), "scenes": scenes}
    # Loudness for social media: -16 LUFS, peaks below -1 dB. The limit here is lower, because AAC raises
    # the peaks a little. Silence cannot be normalised.
    master = [] if voice["provider"] == "silent" else ["-af", "loudnorm=I=-16:TP=-2:LRA=11"]
    audio.ffmpeg("-y", "-v", "error", "-i", "pipe:0", *master, "-ar", str(audio.RATE), "-ac", "1", "-c:a", "aac",
                 "-b:a", "128k", str(assets / "voice.m4a"), stdin=audio.pcm_to_wav(bytes(track), audio.RATE))
    (assets / "timing.json").write_text(json.dumps(timing, ensure_ascii=False, indent=1), encoding="utf-8")
    if module.PAID:
        log(f"  {charged} characters were sent to {voice['provider']}")
    log(f"  voice track: {timing['duration']:.1f} s")
    return timing
