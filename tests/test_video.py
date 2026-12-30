"""From script.json to the finished HyperFrames project, with the silent voice."""
import copy
import json
import os
import re
import shutil
from html.parser import HTMLParser

import pytest
from conftest import ROOT

from deeptok import DeeptokError, cli, compose, listen, programs, render, script, voice

EXAMPLE = ROOT / "examples" / "paper-folding" / "script.json"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is missing")


@pytest.fixture
def raw():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


@pytest.fixture
def project(tmp_path):
    shutil.copy(EXAMPLE, tmp_path / "script.json")
    return tmp_path


# --- script.json ---

def test_example_is_valid_and_uses_every_scene_type(raw):
    assert {s["type"] for s in script.validate(raw)["scenes"]} == set(script.SCENE_TYPES)


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(scenes=[]), "at least one scene"),
    (lambda d: d.update(tittle="x"), "tittle"),
    (lambda d: d.update(language="english"), "two-letter"),
    (lambda d: d.update(theme={"accent": "gold"}), "accent"),
    (lambda d: d["scenes"][0].update(type="intro"), "Scene 1"),
    (lambda d: d["scenes"][0].pop("headline"), "missing headline"),
    (lambda d: d["scenes"][0].update(id="Main Scene"), "not allowed"),
    (lambda d: d["scenes"][0].update(id="guess"), "used twice"),
    (lambda d: d["scenes"][1].update(options=["only one"]), "two to four"),
    (lambda d: d["scenes"][1].update(pause_after=-1), "pause_after"),
    (lambda d: d["scenes"][2].update(left="x"), "left"),
    (lambda d: d["scenes"][3].update(value="many"), "number"),
    (lambda d: d["scenes"][5].update(sentences=["one"]), "exactly two"),
    (lambda d: d["scenes"][0].update(headline=1984), "headline"),
    (lambda d: d["scenes"][0].update(id="badge"), "not allowed"),
    (lambda d: d["scenes"][2]["left"].update(big=10), "big"),
    (lambda d: d.update(theme=None), "theme"),
    (lambda d: d.update(title="\ud800"), "does not exist"),
    (lambda d: d["scenes"][3].update(value=float("nan")), "does not exist"),
    (lambda d: d["scenes"][3].update(value=10 ** 400), "15 digits"),
    (lambda d: d["scenes"][0].update(type=[]), "Scene 1"),
    (lambda d: d.update(badge=None), "badge"),
    (lambda d: d["scenes"][6].update(sentences=[""]), "list of texts"),
])
def test_mistakes_are_explained(raw, change, message):
    data = copy.deepcopy(raw)
    change(data)
    with pytest.raises(DeeptokError, match=message):
        script.validate(data)


def test_broken_json_names_the_line(tmp_path):
    (tmp_path / "script.json").write_text('{\n "title": }', encoding="utf-8")
    with pytest.raises(DeeptokError, match="line 2"):
        script.load(tmp_path)


# --- word times ---

def test_measured_times_are_mapped_to_the_shown_words():
    measured = [{"word": w, "start": i, "end": i + 0.5} for i, w in enumerate(["It", "costs", "forty", "five", "euros"])]
    assert voice.word_times("It costs 45|forty_five euros.", 5.0, measured) == [
        ("It", 0, 0.5), ("costs", 1, 1.5), ("45", 2, 3.5), ("euros.", 4, 4.5)]


def test_estimated_times_fill_the_sentence():
    for measured in (None, [{"word": "x", "start": 0, "end": 1}]):          # none, or a different number of words
        times = voice.word_times("One extraordinarily long word", 3.0, measured)
        assert times[0][1] == 0 and times[-1][2] == pytest.approx(2.85)
        assert times[1][2] - times[1][1] > times[0][2] - times[0][1]


# --- the whole way ---

class Balance(HTMLParser):
    VOID = {"meta", "br", "link"}

    def __init__(self):
        super().__init__()
        self.stack, self.ids = [], []

    def handle_starttag(self, tag, attrs):
        self.ids += [v for k, v in attrs if k == "id"]
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.ids += [v for k, v in attrs if k == "id"]

    def handle_endtag(self, tag):
        assert self.stack.pop() == tag


@needs_ffmpeg
def test_voice_and_compose(project, capsys):
    assert cli.main(["voice", str(project), "--provider", "silent"]) == 0
    assert cli.main(["compose", str(project)]) == 0
    build = project / "build"
    timing = json.loads((build / "assets" / "timing.json").read_text(encoding="utf-8"))
    assert timing["duration"] > 30 and (build / "assets" / "voice.m4a").stat().st_size > 1000
    times = [w for s in timing["scenes"] for t in s["sentences"] for w in t["words"]]
    assert all(a["start"] <= a["end"] <= b["start"] + 0.001 for a, b in zip(times, times[1:]))
    ids = []
    for file in [build / "index.html", *(build / "compositions").glob("*.html")]:
        page = Balance()
        page.feed(file.read_text(encoding="utf-8"))
        assert page.stack == [], file
        ids += [i for i in page.ids if i != "root"]
    hosts = [s["id"] for s in timing["scenes"]] + ["captions"]
    assert sorted(ids) == sorted(set(ids)) and set(hosts) <= set(ids)
    slots = re.findall(r'data-start="([\d.]+)" data-duration="([\d.]+)" data-track-index="1"', (build / "index.html").read_text(encoding="utf-8"))
    for (start, length), (following, _) in zip(slots, slots[1:]):
        assert float(start) + float(length) == pytest.approx(float(following), abs=0.002)


@needs_ffmpeg
def test_text_is_escaped(project, raw):
    raw["scenes"][0]["headline"] = "<script>alert(1)</script>"
    raw["scenes"][0]["sentences"][0] = 'Take "one" <b>sheet</b> & fold.'
    (project / "script.json").write_text(json.dumps(raw), encoding="utf-8")
    assert cli.main(["voice", str(project), "--provider", "silent"]) == cli.main(["compose", str(project)]) == 0
    pages = "".join(f.read_text(encoding="utf-8") for f in (project / "build" / "compositions").glob("*.html"))
    assert "alert(1)</script>" not in pages and "<b>sheet" not in pages and "&lt;b&gt;sheet" in pages


@needs_ffmpeg
def test_finished_sentences_are_not_spoken_again(project, monkeypatch):
    from deeptok.providers import silent
    calls = []
    original = silent.synthesize
    monkeypatch.setattr(silent, "synthesize", lambda text, *a: calls.append(text) or original(text, *a))
    data = script.load(project)
    data["voice"] = {"provider": "silent"}
    voice.build(data, project / "build", log=lambda _: None)
    assert len(calls) == len(voice.sentences_with_context(data))
    calls.clear()
    data["scenes"][0]["sentences"][0] = "Take a new sheet."
    voice.build(data, project / "build", log=lambda _: None)
    assert calls == ["Take a new sheet."]


@needs_ffmpeg
def test_compose_notices_a_changed_script(project, raw, capsys):
    cli.main(["voice", str(project), "--provider", "silent"])
    raw["scenes"][0]["sentences"][0] = "Something else."
    (project / "script.json").write_text(json.dumps(raw), encoding="utf-8")
    assert cli.main(["compose", str(project)]) == 1
    assert "script changed" in capsys.readouterr().err


@needs_ffmpeg
@pytest.mark.parametrize("change", [{"pause_after": 4}, {"sentences": ["How thick|tick does it get?"]}])
def test_compose_notices_a_new_pause_or_pronunciation(project, raw, change):
    cli.main(["voice", str(project), "--provider", "silent"])
    raw["scenes"][1].update(change)
    (project / "script.json").write_text(json.dumps(raw), encoding="utf-8")
    assert cli.main(["compose", str(project)]) == 1


@needs_ffmpeg
def test_damaged_timing_is_explained(project, capsys):
    cli.main(["voice", str(project), "--provider", "silent"])
    file = project / "build" / "assets" / "timing.json"
    good = json.loads(file.read_text(encoding="utf-8"))
    broken = ["", "[]", "null", '{"script": 1}', file.read_text(encoding="utf-8")[:300]]
    for change in (lambda t: t.pop("duration"), lambda t: t.update(duration="1"), lambda t: t.update(duration=float("nan")),
                   lambda t: t["scenes"].pop(), lambda t: t["scenes"][0].update(start=-1),
                   lambda t: t["scenes"][0]["sentences"][0].update(words=[]),
                   lambda t: t["scenes"][0]["sentences"][0]["words"][0].update(start="0});evil(")):
        data = copy.deepcopy(good)
        change(data)
        broken.append(json.dumps(data))
    capsys.readouterr()
    for text in broken:
        file.write_text(text, encoding="utf-8")
        assert cli.main(["compose", str(project)]) == 1, text[:80]
        assert "Run `python -m deeptok voice`" in capsys.readouterr().err
    file.write_text(json.dumps(good), encoding="utf-8")
    assert cli.main(["compose", str(project)]) == 0
    (file.parent / "voice.m4a").write_text("#EXTM3U\nfile:///etc/passwd", encoding="utf-8")
    assert cli.main(["compose", str(project)]) == 1
    (file.parent / "voice.m4a").unlink()
    assert cli.main(["compose", str(project)]) == 1


@needs_ffmpeg
def test_very_small_number(project, raw):
    raw["scenes"][3]["value"] = 0.00001
    (project / "script.json").write_text(json.dumps(raw), encoding="utf-8")
    assert cli.main(["voice", str(project), "--provider", "silent"]) == cli.main(["compose", str(project)]) == 0
    assert "minimumFractionDigits: 5" in (project / "build" / "compositions" / "moon.html").read_text(encoding="utf-8")


@needs_ffmpeg
@pytest.mark.parametrize("command", ["render", "check"])
def test_foreign_pages_are_replaced_before_chrome_sees_them(project, monkeypatch, command):
    assert cli.main(["voice", str(project), "--provider", "silent"]) == 0
    pages = project / "build" / "compositions"
    pages.mkdir()
    for file in (project / "build" / "index.html", pages / "hook.html", pages / "extra.html"):
        file.write_text("<script>evil()</script>", encoding="utf-8")
    seen = []

    def look(folder, *args):
        seen.extend(f.read_text(encoding="utf-8") for f in folder.rglob("*.html"))
        return {"ok": True, "errors": [], "warnings": 0}
    monkeypatch.setattr(render, command, look)
    assert cli.main([command, str(project)]) == 0
    assert len(seen) == 9 and not any("evil" in page for page in seen)


def test_keys_do_not_reach_other_programs(keys):
    assert "test-key-123" not in programs.environment().values()


@pytest.mark.parametrize("name", ["build", "build/compositions", "build/index.html"])
def test_links_in_the_build_folder_are_refused(project, tmp_path_factory, name, capsys):
    outside = tmp_path_factory.mktemp("outside")
    link = project / name
    link.parent.mkdir(exist_ok=True)
    if name.endswith(".html"):
        (outside / "file").write_text("keep", encoding="utf-8")
        try:
            link.symlink_to(outside / "file")
        except OSError:
            pytest.skip("Windows allows file links only in developer mode")
    elif os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    before = [(f.name, f.read_bytes()) for f in outside.iterdir()]
    for command in ("voice", "compose", "render"):
        assert cli.main([command, str(project)]) == 1
        assert "is a link" in capsys.readouterr().err
    assert [(f.name, f.read_bytes()) for f in outside.iterdir()] == before


def test_programs_in_the_current_folder_are_ignored(tmp_path, monkeypatch):
    for name in ("ffmpeg", "ffmpeg.exe"):
        (tmp_path / name).write_bytes(b"")
        (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(tmp_path)]))
    with pytest.raises(DeeptokError, match="ffmpeg was not found"):
        programs.find("ffmpeg")


def test_only_generated_files_reach_hyperframes(tmp_path, monkeypatch):
    checked = tmp_path / "checked.js"
    checked.write_bytes(b"gsap")
    monkeypatch.setattr(render.downloads, "fetch", lambda *_: checked)
    font = "inter-latin-400-normal.woff2"
    for name in (f"assets/fonts/{font}", "assets/gsap.min.js", "index.html", ".env", "ffmpeg.exe", "package.json", "hyperframes.json", "compositions/a.html"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
    with render._workspace(tmp_path) as work:
        copied = {f.relative_to(work).as_posix() for f in work.rglob("*") if f.is_file()}
        assert (work / "assets" / "gsap.min.js").read_bytes() == b"gsap"
        assert (work / "assets" / "fonts" / font).read_bytes() != b"x"
    assert {f for f in copied if not f.startswith("assets/")} == {"compositions/a.html", "index.html"}


@needs_ffmpeg
def test_loudness_and_silences(tmp_path):
    from deeptok import audio
    file = tmp_path / "tone.m4a"
    audio.ffmpeg("-v", "error", "-f", "lavfi", "-i", "aevalsrc='if(between(t,1,3),0,0.3*sin(2*PI*440*t))':s=44100:d=4",
                 "-c:a", "aac", "-b:a", "128k", str(file))
    (start, length), = listen.silences(file, 1.2, 4.0)
    assert start == pytest.approx(1.0, abs=0.1) and length == pytest.approx(2.0, abs=0.15)
    lufs, peak = listen.loudness(file)
    assert -30 < lufs < -5 and -12 < peak < -3


def test_dry_run_sends_and_writes_nothing(project, capsys):
    assert cli.main(["make", str(project), "--provider", "elevenlabs", "--dry-run"]) == 0
    assert "charged by the service" in capsys.readouterr().out
    assert not (project / "build").exists()


def test_order_of_the_steps_is_explained(project, capsys):
    assert cli.main(["compose", str(project)]) == 1
    assert "deeptok voice" in capsys.readouterr().err
    with pytest.raises(DeeptokError, match="compose"), render._workspace(project / "build"):
        pass


def test_caption_groups_are_short():
    words = [{"text": t, "start": i, "end": i + 1} for i, t in enumerate("one two three four five sixsixsix sevenseven eight".split())]
    data = {"scenes": [{"type": "title", "sentences": ["x"]}]}
    groups = compose.caption_groups(data, {"scenes": [{"sentences": [{"words": words}]}]})
    assert [len(g) for g in groups] == [4, 2, 2] and sum(groups, []) == words


def test_summary_of_the_layout_report():
    report = {"ok": False, "lint": {"errorCount": 1, "warningCount": 2, "findings": [
        {"severity": "error", "message": "too wide", "sourceFile": "a.html"}, {"severity": "warning", "message": "meh"}]}}
    assert render.summarise(report) == {"ok": False, "errors": ["a.html: too wide"], "warnings": 2}
    assert render.summarise({"ok": True, "lint": {"errorCount": 0, "warningCount": 0}})["ok"]
