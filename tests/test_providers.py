"""What each service would receive. Nothing leaves the computer."""
import base64
import io
import json
import wave
import xml.etree.ElementTree as ET

import pytest
from conftest import settings

from deeptok import DeeptokError, net, providers
from deeptok.providers import azure, base, cartesia, elevenlabs, inworld, piper, silent

TEXT = "That is *not* / free. / At 100 km/h it costs more."
AUDIO = b"ID3 fake"
PCM = b"\x01\x00\x02\x00" * 50


def answer(data=None, body=None):
    return net.Response(200, {}, body if body is not None else json.dumps(data).encode())


def test_provider_text():
    assert elevenlabs.provider_text(TEXT, settings("elevenlabs")) == \
        "That is NOT … free. … At 100 kilometers per hour it costs more."
    assert elevenlabs.provider_text("A / B", settings("elevenlabs", pause="break", pause_ms=500)) == 'A <break time="0.5s" /> B'
    assert inworld.provider_text(TEXT, settings("inworld")) == \
        'That is NOT <break time="400ms" /> free. <break time="400ms" /> At 100 kilometers per hour it costs more.'
    assert cartesia.provider_text(TEXT, settings("cartesia")) == \
        'That is not <break time="400ms"/> free. <break time="400ms"/> At 100 km/h it costs more.'
    assert azure.provider_text("Cost & *use* / <new>", settings("azure")) == 'Cost &amp; use <break time="400ms"/> &lt;new&gt;'
    assert "<emphasis" in azure.provider_text("*use*", settings("azure", emphasis=True))


def test_inworld_only_20_pauses_then_commas():
    text = inworld.provider_text(" / ".join(f"w{i}" for i in range(23)), settings("inworld"))
    assert text.count("<break") == 20 and text.endswith("w20, w21, w22")


def test_elevenlabs_request(line, keys):
    characters = list("Not free")
    fake = line(answer({"audio_base64": base64.b64encode(AUDIO).decode(), "alignment": {
        "characters": characters, "character_start_times_seconds": [i / 10 for i in range(8)],
        "character_end_times_seconds": [i / 10 + 0.1 for i in range(8)]}}))
    speech = elevenlabs.synthesize("*Not* free", settings("elevenlabs", speed=0.9), "Before.", "After.")
    request = fake.requests[0]
    assert request.url == "https://api.elevenlabs.io/v1/text-to-speech/voice-1/with-timestamps?output_format=mp3_44100_128"
    assert request.headers["xi-api-key"] == "test-key-123"
    assert request.json() == {"text": "NOT free", "model_id": "eleven_v4", "language_code": "en",
                              "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": 0.9},
                              "previous_text": "Before.", "next_text": "After."}
    assert speech.audio == AUDIO and speech.characters == 8
    assert speech.words == [{"word": "Not", "start": 0.0, "end": 0.3}, {"word": "free", "start": 0.4, "end": 0.8}]


def test_inworld_request(line, keys):
    fake = line(answer({"audioContent": base64.b64encode(AUDIO).decode(), "usage": {"processedCharactersCount": 42},
                        "timestampInfo": {"wordAlignment": {"words": ["Not", "free."], "wordStartTimeSeconds": [0, 0.3],
                                                            "wordEndTimeSeconds": [0.2, 0.6]}}}))
    speech = inworld.synthesize("*Not* free.", settings("inworld"), "Before *now*.", "After.")
    request = fake.requests[0]
    assert request.headers["Authorization"] == "Basic test-key-123"
    assert request.json()["synthesisContext"] == {"previousRequests": [{"text": "Before NOW."}]}
    assert "After" not in json.dumps(request.json())
    assert speech.characters == 42 and speech.words[1] == {"word": "free", "start": 0.3, "end": 0.6}


def events(*items):
    return "".join(f"data: {json.dumps(e)}\n\n" for e in items).encode()


def test_cartesia_request(line, keys):
    fake = line(answer(body=events(
        {"type": "chunk", "data": base64.b64encode(PCM[:100]).decode()},
        {"type": "timestamps", "word_timestamps": {"words": ["Not", "free."], "start": [0, 0.3], "end": [0.2, 0.6]}},
        {"type": "chunk", "data": base64.b64encode(PCM[100:]).decode()}, {"type": "done"})))
    speech = cartesia.synthesize("Not free.", settings("cartesia"))
    assert fake.requests[0].headers["Authorization"] == "Bearer test-key-123"
    assert fake.requests[0].json()["voice"] == {"id": "voice-1"}
    with wave.open(io.BytesIO(speech.audio)) as w:
        assert w.getframerate() == 44100 and w.readframes(w.getnframes()) == PCM
    assert [w["word"] for w in speech.words] == ["Not", "free"]


def test_cartesia_error_inside_the_stream(line, keys):
    line(answer(body=events({"type": "error", "title": "Bad voice", "message": "unknown id"})))
    with pytest.raises(net.SpeechError, match="unknown id"):
        cartesia.synthesize("x", settings("cartesia"))


def test_azure_request(line, keys, monkeypatch):
    monkeypatch.setenv("AZURE_SPEECH_REGION", "swedencentral")
    fake = line(answer(body=AUDIO))
    voice = settings("azure", voice_id="de-DE-Florian:DragonHDLatestNeural", parameters="temperature=0.8")
    speech = azure.synthesize("Cost & *use* / more", voice)
    request = fake.requests[0]
    assert request.url == "https://swedencentral.tts.speech.microsoft.com/cognitiveservices/v1"
    assert request.headers["Ocp-Apim-Subscription-Key"] == "test-key-123"
    root = ET.fromstring(request.body.decode())
    element = root.find("{http://www.w3.org/2001/10/synthesis}voice")
    assert root.get("{http://www.w3.org/XML/1998/namespace}lang") == "de-DE"
    assert element.get("parameters") == "temperature=0.8" and "Cost & use" in "".join(element.itertext())
    assert speech.words is None and speech.audio == AUDIO


def test_azure_rejects_a_strange_region(monkeypatch):
    monkeypatch.setenv("AZURE_SPEECH_REGION", "evil.example.org/x")
    with pytest.raises(DeeptokError, match="invalid region"):
        azure.host(settings("azure"))


@pytest.mark.parametrize("module, data", [
    (elevenlabs, {"voices": [{"voice_id": "v1", "name": "A", "labels": {"gender": "male"}}]}),
    (inworld, {"voices": [{"voiceId": "v1", "displayName": "A", "gender": "MALE"}]}),
    (cartesia, {"data": [{"id": "v1", "name": "A", "gender": "male"}]}),
    (azure, [{"ShortName": "v1", "DisplayName": "A", "Gender": "Male", "Locale": "en-US"},
             {"ShortName": "v2", "DisplayName": "B", "Gender": "Female", "Locale": "de-DE"}]),
])
def test_list_voices(line, keys, module, data):
    fake = line(answer(data))
    assert module.list_voices(settings(module.NAME), "en") == [{"id": "v1", "name": "A", "gender": "male"}]
    assert fake.requests[0].method == "GET"


@pytest.mark.parametrize("module", [m for m in providers.PROVIDERS.values() if m.PAID])
def test_paid_providers_need_a_key_and_a_voice(module, monkeypatch):
    with pytest.raises(DeeptokError, match=f"{module.KEY} is not set"):
        module.synthesize("Hello", settings(module.NAME))
    monkeypatch.setenv(module.KEY, "test-key-123")
    with pytest.raises(DeeptokError, match="no voice chosen"):
        module.synthesize("Hello", settings(module.NAME, voice_id=""))


def test_settings_reject_typos():
    with pytest.raises(DeeptokError, match="sped"):
        settings("elevenlabs", sped=1)
    with pytest.raises(DeeptokError, match="Unknown voice provider"):
        providers.settings({"provider": "nobody"}, "en")


@pytest.mark.parametrize("provider, change", [("piper", {"speed": 0}), ("piper", {"speed": 0.0000001}),
                                              ("silent", {"characters_per_second": 0.0000001})])
def test_settings_reject_values_that_need_endless_audio(provider, change):
    with pytest.raises(DeeptokError, match="must be a number from"):
        providers.settings({"provider": provider, **change}, "en")


@pytest.mark.parametrize("name", ["../../evil", "C:/evil", "en_US-x/../y-low"])
def test_piper_rejects_paths_as_voice(name):
    with pytest.raises(DeeptokError, match="not a voice name"):
        piper._name(settings("piper", voice_id=name))


@pytest.mark.parametrize("change", [{"lexicon": ["a"]}, {"lexicon": {"a": 1}}, {"instruction": None}, {"pause_ms": "400"},
                                    {"pause_ms": float("nan")}, {"emphasis": 1}, {"timeout": 0}, {"voice_id": 5}])
def test_settings_of_the_wrong_type_are_explained(change):
    with pytest.raises(DeeptokError, match='voice: "'):
        settings("inworld", **change)


def test_silent_is_as_long_as_the_text():
    short, long = (silent.synthesize(t, providers.settings({"provider": "silent"}, "en")) for t in ("Hi.", "word " * 30))
    assert len(short.audio) < len(long.audio) and base64.b64encode(short.audio)[:4] == b"UklG"      # RIFF
    assert isinstance(short, base.Speech)
