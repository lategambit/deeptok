"""Builds the HyperFrames project (index.html and one file per scene) from script and word times.

Every element appears together with the word that names it: the times come from timing.json, not from
guesses. After a change to the script it is enough to run `voice` and `compose` again.
"""
from __future__ import annotations

import html
import json
import math
import shutil
from decimal import Decimal
from pathlib import Path

from . import DeeptokError
from .markup import PUNCTUATION, split_tokens
from .voice import spoken_part

W, H = 1080, 1920
# Readable content stays between y = 168 and y = 1330; phone apps cover the rest with buttons.
CAPTION_TOP = 1215
GSAP = "assets/gsap.min.js"           # render.py puts the checked file there
ASSETS = Path(__file__).resolve().parent / "assets"
FONTS = [("Inter", 400, "inter-latin-400-normal"), ("Inter", 600, "inter-latin-600-normal"),
         ("Inter", 800, "inter-latin-800-normal"), ("Playfair Display", 700, "playfair-display-latin-700-normal")]

BLUR_IN = 'tl.fromTo("{sel}", {{opacity: 0, filter: "blur(6px)"}}, {{opacity: 1, filter: "blur(0px)", duration: 0.16, ease: "power2.out"}}, {t});'
RISE_IN = 'tl.fromTo("{sel}", {{opacity: 0, y: 26}}, {{opacity: 1, y: 0, duration: 0.5, ease: "expo.out"}}, {t});'
STAMP_IN = 'tl.fromTo("{sel}", {{opacity: 0, scale: 1.6, rotation: -12}}, {{opacity: 1, scale: 1, rotation: -6, duration: 0.32, ease: "expo.out"}}, {t});'


def rgba(colour: str, alpha: float) -> str:
    return f"rgba({int(colour[1:3], 16)},{int(colour[3:5], 16)},{int(colour[5:7], 16)},{alpha})"


def fit(text: str, largest: int, width: int, height: int, smallest: int = 40) -> int:
    """The largest font size at which the longest word fits the width and all lines fit the height."""
    longest = max((len(w) for w in text.split()), default=1)
    size = min(largest, int(width / (longest * 0.6)))
    while size > smallest and math.ceil(len(text) * size * 0.55 / width) * size * 1.12 > height:
        size -= 2
    return size


class Scene:
    """Collects the HTML, CSS and animation of one scene. Times are local to the scene."""

    def __init__(self, scene: dict, timing: dict, host: float, slot: float, theme: dict):
        self.scene, self.timing, self.host, self.slot, self.theme = scene, timing, host, slot, theme
        self.id = scene["id"]
        self.css: list[str] = []
        self.body: list[str] = []
        self.js: list[str] = []

    # --- times ---

    def start(self, sentence: int) -> float:
        return round(self.timing["sentences"][sentence]["start"] - self.host, 3)

    def end(self, sentence: int) -> float:
        return round(self.timing["sentences"][sentence]["end"] - self.host, 3)

    def words(self, sentence: int) -> list[dict]:
        return self.timing["sentences"][sentence]["words"]

    def when(self, text: str, fallback: float) -> float:
        """Local time at which the voice says the first word of `text`, or the fallback."""
        wanted = [w.strip(PUNCTUATION).casefold() for w in str(text).split()]
        wanted = [w for w in wanted if w]
        for sentence in self.timing["sentences"]:
            for word in sentence["words"]:
                if wanted and word["text"].strip(PUNCTUATION).casefold() == wanted[0]:
                    return round(word["start"] - self.host, 3)
        return fallback

    # --- building blocks ---

    def sel(self, name: str) -> str:
        return f"#{self.id}-{name}"

    def add(self, name: str, top: int, inner: str, css: str = "", serif: bool = False, extra: str = "") -> None:
        """One absolutely placed line or box. `inner` is HTML; plain text must be escaped by the caller."""
        self.css.append(f"    {self.sel(name)} {{ {css} }}")
        self.body.append(f'    <div id="{self.id}-{name}" class="clip{" serif" if serif else ""}" data-start="0" '
                         f'data-duration="{self.slot}" style="top:{top}px" {extra}>{inner}</div>')

    def run(self, template: str, name: str, t: float) -> None:
        self.js.append("    " + template.format(sel=self.sel(name), t=max(0, t)))

    def spoken_words(self, name: str, sentence: int) -> str:
        """The sentence as spans that appear one by one with the voice."""
        spans = []
        for i, word in enumerate(self.words(sentence)):
            self.run(BLUR_IN, f"{name}-{i}", round(word["start"] - self.host, 3))
            spans.append(f'<span id="{self.id}-{name}-{i}">{html.escape(word["text"])}</span>')
        return " ".join(spans)

    def text(self, sentence: int) -> str:
        return self.timing["sentences"][sentence]["text"]

    def render(self) -> str:
        nl = "\n"
        return f"""<template>
  <style>
    #root {{ position: absolute; inset: 0; font-family: "Inter", sans-serif; color: {self.theme["text"]}; }}
    #root .clip {{ position: absolute; left: 0; width: 100%; text-align: center; box-sizing: border-box; }}
    #root .serif {{ font-family: "Playfair Display", serif; font-weight: 700; font-variant-numeric: lining-nums; }}
{nl.join(self.css)}
  </style>
  <div id="root" data-composition-id="{self.id}" data-width="{W}" data-height="{H}">
{nl.join(self.body)}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
{nl.join(self.js)}
    window.__timelines["{self.id}"] = tl;
  </script>
</template>
"""


# --- Scene types. Each returns nothing and fills the Scene; captions are switched off in CAPTIONED. ---

def _title(s: Scene, d: dict) -> None:
    accent = s.theme["accent"]
    size = fit(d["headline"], 132, 920, 460)
    if d["kicker"]:
        s.add("kicker", 370, html.escape(d["kicker"]), "font-size: 44px; font-weight: 600; opacity: 0.8;")
    s.add("headline", 460, html.escape(d["headline"]), f"font-size: {size}px; line-height: 1.08; padding: 0 80px;", serif=True)
    if d["stamp"]:
        s.add("stamp", 960, f'<span id="{s.id}-stamp-in">{html.escape(d["stamp"])}</span>')
        s.css.append(f"    {s.sel('stamp-in')} {{ display: inline-block; font-size: {fit(d['stamp'], 92, 800, 110)}px; "
                     f"font-weight: 800; letter-spacing: 0.06em; color: {accent}; border: 7px solid {accent}; "
                     f"border-radius: 10px; padding: 6px 34px 10px; }}")
        s.run(STAMP_IN, "stamp-in", s.when(d["stamp"], s.start(len(d["sentences"]) - 1)))


def _number(s: Scene, d: dict) -> None:
    value, accent = d["value"], s.theme["accent"]
    digits = max(0, -Decimal(str(value)).normalize().as_tuple().exponent)
    # The counter always starts at 0; the format uses a fixed locale so that every render looks the same.
    locale = {"en": "en-US", "de": "de-DE"}.get(s.scene["language"], s.scene["language"])
    options = f"{{minimumFractionDigits: {digits}, maximumFractionDigits: {digits}}}"
    prefix, suffix = html.escape(d["prefix"]), html.escape(d["suffix"])
    length = len(f"{value:,}") + len(d["prefix"]) + len(d["suffix"])
    size = min(260, int(960 / (length * 0.56)))
    if d["kicker"]:
        s.add("kicker", 420, html.escape(d["kicker"]), "font-size: 54px; font-weight: 600; padding: 0 80px;")
        s.run(RISE_IN, "kicker", s.start(0))
    s.add("value", 760 - size // 2, f'{prefix}<span id="{s.id}-count">0</span>{suffix}',
          f"font-size: {size}px; line-height: 1; color: {accent}; white-space: nowrap;", serif=True)
    if d["label"]:
        s.add("label", 760 + size // 2 + 40, html.escape(d["label"]), "font-size: 54px; font-weight: 600; padding: 0 80px;")
    # Start with the word that shows the same digits ("439,804"), otherwise with the first number spoken.
    numbers = [("".join(c for c in w["text"] if c.isdigit()), round(w["start"] - s.host, 3))
               for sentence in s.timing["sentences"] for w in sentence["words"]]
    numbers = [(digits_shown, t) for digits_shown, t in numbers if digits_shown]
    same = [t for digits_shown, t in numbers if digits_shown == "".join(c for c in str(value) if c.isdigit())]
    at = same[0] if same else numbers[0][1] if numbers else s.start(0)
    s.js.append(f"""    tl.fromTo("{s.sel('value')}", {{opacity: 0}}, {{opacity: 1, duration: 0.2}}, {at});
    const n = {{v: 0}};
    const el = document.querySelector("{s.sel('count')}");
    tl.fromTo(n, {{v: 0}}, {{v: {value}, duration: 1.0, ease: "power3.out", onUpdate: () => {{ el.textContent = n.v.toLocaleString("{locale}", {options}); }}}}, {at});""")
    if d["label"]:
        s.run(RISE_IN, "label", round(at + 0.25, 3))


def _question(s: Scene, d: dict) -> None:
    accent, count = s.theme["accent"], len(d["options"])
    top = 800 if count <= 3 else 700
    size = fit(" ".join(s.text(i) for i in range(len(d["sentences"]))), 92, 920, top - 400)
    s.add("question", 330, "<br>".join(s.spoken_words(f"q{i}", i) for i in range(len(d["sentences"]))),
          f"font-size: {size}px; line-height: 1.12; padding: 0 80px;", serif=True)
    done = s.end(len(d["sentences"]) - 1)
    for i, option in enumerate(d["options"]):
        s.add(f"option{i}", top + i * 130, f"<b>{'ABCD'[i]}</b>{html.escape(str(option))}",
              f"left: 160px !important; width: 760px !important; text-align: left !important; font-weight: 600; "
              f"font-size: {fit('W ' + str(option), 52, 640, 64, 28)}px; background: {s.theme['panel']}; "
              f"border: 3px solid {rgba(accent, 0.45)}; border-radius: 28px; padding: 22px 34px;")
        s.css.append(f"    {s.sel(f'option{i}')} b {{ display: inline-block; width: 64px; color: {accent}; font-weight: 800; }}")
        s.js.append(f'    tl.fromTo("{s.sel(f"option{i}")}", {{opacity: 0, x: 60}}, {{opacity: 1, x: 0, duration: 0.45, ease: "expo.out"}}, {round(done + 0.05 + i * 0.08, 3)});')
    if d["hint"]:
        s.add("hint", top + count * 130 + 25, html.escape(d["hint"]), f"font-size: 40px; font-weight: 600; color: {accent};",
              extra="data-layout-allow-caption-zone")
        s.js.append(f'    tl.fromTo("{s.sel("hint")}", {{opacity: 0}}, {{opacity: 1, duration: 0.25}}, {round(done + 0.4, 3)});')


def _compare(s: Scene, d: dict) -> None:
    accent, text = s.theme["accent"], s.theme["text"]
    if d["top"]:
        s.add("top", 340, f"<span>{html.escape(d['top'])}</span>", "")
        s.css.append(f"    {s.sel('top')} span {{ display: inline-block; font-size: 50px; font-weight: 600; "
                     f"background: {s.theme['panel']}; border-radius: 26px; padding: 16px 40px; }}")
        s.run(RISE_IN, "top", 0.05)
    s.add("lines", 440, f'<svg width="1080" height="260" viewBox="0 0 1080 260">'
          f'<path id="{s.id}-path-left" d="M540 0 C540 120 290 110 290 250" stroke="{text}" stroke-opacity="0.5" stroke-width="5" fill="none" stroke-dasharray="400"/>'
          f'<path id="{s.id}-path-right" d="M540 0 C540 120 790 110 790 250" stroke="{accent}" stroke-width="6" fill="none" stroke-dasharray="400"/></svg>')
    s.js.append(f'    tl.fromTo(["{s.sel("path-left")}", "{s.sel("path-right")}"], {{strokeDashoffset: 400}}, {{strokeDashoffset: 0, duration: 0.6, ease: "power2.inOut", stagger: 0.08}}, 0.25);')
    last = len(d["sentences"]) - 1
    for side, x, colour, fallback in (("left", 70, text, s.start(0) + 0.6), ("right", 570, accent, s.start(last) + 0.6)):
        part = d[side]
        box = f"left: {x}px !important; width: 440px !important; color: {colour};"
        s.add(f"{side}-title", 720, html.escape(part["title"]), f"{box} font-size: {fit(part['title'], 56, 440, 130, 30)}px; font-weight: 600;")
        s.run(RISE_IN, f"{side}-title", 0.7)
        if part.get("big"):
            s.add(f"{side}-big", 850, html.escape(part["big"]), f"{box} font-size: {fit(part['big'], 104, 440, 230)}px; line-height: 1.05;", serif=True)
            s.run(BLUR_IN, f"{side}-big", s.when(part["big"], fallback))
        if part.get("note"):
            s.add(f"{side}-note", 1030, html.escape(part["note"]), f"{box} font-size: 40px; line-height: 1.25;")


def _term(s: Scene, d: dict) -> None:
    accent, last = s.theme["accent"], len(d["sentences"]) - 1
    if d["kicker"]:
        s.add("kicker", 390, html.escape(d["kicker"]), "font-size: 48px; font-weight: 600; opacity: 0.8; padding: 0 80px;")
        s.run(RISE_IN, "kicker", s.start(0))
    size = fit(d["term"], 132, 940, 280)
    s.add("term", 470, html.escape(d["term"]), f"font-size: {size}px; line-height: 1.04; padding: 0 70px; color: {accent};", serif=True)
    s.run(BLUR_IN, "term", s.when(d["term"], s.start(0)))
    s.add("rule", 790, "<div></div>")
    s.css.append(f"    {s.sel('rule')} div {{ width: 140px; height: 5px; margin: 0 auto; background: {accent}; border-radius: 3px; }}")
    s.add("definition", 840, s.spoken_words("def", last),
          f"font-size: {fit(s.text(last), 64, 880, 340)}px; font-weight: 600; line-height: 1.22; padding: 0 100px;")


def _myth(s: Scene, d: dict) -> None:
    accent, warning = s.theme["accent"], s.theme["warning"]
    if d["kicker"]:
        s.add("kicker", 340, html.escape(d["kicker"]), "font-size: 50px; font-weight: 600; opacity: 0.8;")
        s.run(RISE_IN, "kicker", 0.05)
    s.add("myth", 420, s.spoken_words("m", 0), f"font-size: {fit(s.text(0), 96, 920, 260)}px; line-height: 1.1; padding: 0 80px;", serif=True)
    s.add("stamp", 720, f'<span id="{s.id}-stamp-in">{html.escape(d["stamp"])}</span>')
    s.css.append(f"    {s.sel('stamp-in')} {{ display: inline-block; font-size: 64px; font-weight: 800; color: {warning}; "
                 f"letter-spacing: 0.1em; border: 6px solid {warning}; border-radius: 10px; padding: 4px 26px 8px; }}")
    s.run(STAMP_IN, "stamp-in", s.start(1))
    s.js.append(f'    tl.fromTo("{s.sel("myth")}", {{opacity: 1}}, {{opacity: 0.55, duration: 0.3}}, {round(s.start(1) + 0.2, 3)});')
    s.add("truth", 870, s.spoken_words("t", 1),
          f"font-size: {fit(s.text(1), 96, 920, 400)}px; line-height: 1.1; padding: 0 80px; color: {accent};", serif=True)


def _quote(s: Scene, d: dict) -> None:
    accent, text = s.theme["accent"], s.theme["text"]
    if d["label"]:
        s.add("label", 380, html.escape(d["label"]), f"font-size: 36px; font-weight: 800; color: {accent}; letter-spacing: 0.16em;")
        s.run(RISE_IN, "label", s.start(0))
    whole = " ".join(s.text(i) for i in range(len(d["sentences"])))
    spans = []
    for si in range(len(d["sentences"])):
        for wi, word in enumerate(s.words(si)):
            name = f"w{si}-{wi}"
            spans.append(f'<span id="{s.id}-{name}">{html.escape(word["text"])}</span>')
            s.js.append(f'    tl.fromTo("{s.sel(name)}", {{color: "{rgba(text, 0.3)}"}}, {{color: "{text}", duration: 0.12, ease: "none"}}, {max(0, round(word["start"] - s.host, 3))});')
    s.add("quote", 480, " ".join(spans), f"font-size: {fit(whole, 92, 900, 620)}px; line-height: 1.2; padding: 0 90px;", serif=True)
    if d["footer"]:
        s.add("footer", 1140, html.escape(d["footer"]), "font-size: 34px; font-weight: 600; opacity: 0.8;")


BUILDERS = {"title": _title, "number": _number, "question": _question, "compare": _compare,
            "term": _term, "myth": _myth, "quote": _quote}


def captioned(scene: dict) -> range:
    """Indexes of the sentences that get captions. Where the text already stands large in the picture,
    there are none; otherwise viewers would read the same sentence twice."""
    count = len(scene["sentences"])
    if scene["type"] in ("question", "myth", "quote"):
        return range(0)
    return range(count - 1) if scene["type"] == "term" else range(count)


def caption_groups(script: dict, timing: dict) -> list[list[dict]]:
    """Up to four words or 24 characters at a time."""
    groups = []
    for scene, times in zip(script["scenes"], timing["scenes"]):
        for index in captioned(scene):
            current: list[dict] = []
            for word in times["sentences"][index]["words"]:
                if current and (len(" ".join(w["text"] for w in [*current, word])) > 24 or len(current) == 4):
                    groups.append(current)
                    current = []
                current.append(word)
            groups.append(current)
    return groups


def _captions(groups: list[list[dict]], duration: float, theme: dict) -> str:
    body, js = [], []
    dim = rgba(theme["text"], 0.7)
    for g, words in enumerate(groups):
        start = max(0.1, words[0]["start"] - 0.06)
        following = groups[g + 1][0]["start"] - 0.06 if g + 1 < len(groups) else duration
        end = min(words[-1]["end"] + 0.25, following)
        spans = "".join(f'<span id="cw{g}-{i}">{html.escape(w["text"])}</span>' for i, w in enumerate(words))
        body.append(f'    <div id="cg{g}" class="cg clip" data-start="0" data-duration="{duration}" '
                    f'data-layout-allow-caption-zone><span class="pill">{spans}</span></div>')
        js.append(f'    tl.fromTo("#cg{g}", {{opacity: 0}}, {{opacity: 1, duration: 0.08}}, {round(start, 3)});')
        js.append(f'    tl.to("#cg{g}", {{opacity: 0, duration: 0.08}}, {round(max(end - 0.08, start + 0.08), 3)});')
        for i, w in enumerate(words):
            js.append(f'    tl.fromTo("#cw{g}-{i}", {{color: "{dim}"}}, {{color: "{theme["accent"]}", duration: 0.05}}, {round(w["start"], 3)});')
            js.append(f'    tl.to("#cw{g}-{i}", {{color: "{theme["text"]}", duration: 0.05}}, {round(max(w["end"], w["start"] + 0.05), 3)});')
    nl = "\n"
    return f"""<template>
  <style>
    #root {{ position: absolute; inset: 0; }}
    .cg {{ position: absolute; left: 0; top: {CAPTION_TOP}px; width: 100%; text-align: center; opacity: 0; }}
    .pill {{ display: inline-block; background: {theme["panel"]}; border-radius: 22px; padding: 14px 34px 18px;
      font-family: "Inter", sans-serif; font-size: 54px; font-weight: 600; color: {dim}; }}
    .pill span {{ margin: 0 6px; }}
  </style>
  <div id="root" data-composition-id="captions" data-width="{W}" data-height="{H}">
{nl.join(body)}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
{nl.join(js)}
    window.__timelines["captions"] = tl;
  </script>
</template>
"""


def _index(script: dict, hosts: list[tuple[str, float, float]], duration: float, has_captions: bool) -> str:
    theme, nl = script["theme"], "\n"
    faces = nl.join(f'      @font-face {{ font-family: "{family}"; font-weight: {weight}; '
                    f'src: url("assets/fonts/{name}.woff2") format("woff2"); }}' for family, weight, name in FONTS)
    layers = [f'      <div id="{sid}" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" '
              f'data-start="{start}" data-duration="{slot}" data-track-index="1" data-track-kind="graphics" '
              f'data-width="{W}" data-height="{H}" style="z-index:2"></div>' for sid, start, slot in hosts]
    if script["badge"]:
        layers.append(f'      <div id="badge" class="clip" data-start="0" data-duration="{duration}" '
                      f'data-track-index="3">{html.escape(script["badge"])}</div>')
    if has_captions:
        layers.append(f'      <div id="captions" data-composition-id="captions" data-composition-src="compositions/captions.html" '
                      f'data-start="0" data-duration="{duration}" data-track-index="2" data-track-kind="captions" '
                      f'data-width="{W}" data-height="{H}" style="z-index:5"></div>')
    return f"""<!doctype html>
<html lang="{script["language"]}">
  <head>
    <meta charset="UTF-8" />
    <title>{html.escape(script["title"])}</title>
    <meta name="viewport" content="width={W}, height={H}" />
    <script src="{GSAP}"></script>
    <style>
{faces}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {W}px; height: {H}px; overflow: hidden; background: {theme["background"]}; }}
      #glow {{ position: absolute; inset: 0; background: radial-gradient(120% 70% at 50% 35%, {rgba(theme["panel"], 0.45)} 0%, {rgba(theme["panel"], 0)} 70%); }}
      #badge {{ position: absolute; left: 0; top: 182px; width: 100%; text-align: center; z-index: 6;
        font-family: "Inter", sans-serif; font-size: 30px; font-weight: 600; letter-spacing: 0.2em; color: {theme["accent"]}; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{duration}" data-width="{W}" data-height="{H}">
      <div id="glow"></div>
{nl.join(layers)}
      <audio id="voice" class="clip" src="assets/voice.m4a" data-start="0" data-duration="{duration}" data-track-index="4" data-volume="1"></audio>
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = gsap.timeline({{ paused: true }});
    </script>
  </body>
</html>
"""


def _complete(timing, script: dict) -> bool:
    """Whether timing.json has the shape that voice.py writes: the right words, and times that only go up."""
    last = 0.0

    def span(part: dict) -> tuple[float, float]:
        nonlocal last
        start, end = part["start"], part["end"]
        for value in (start, end):
            if type(value) not in (int, float) or not 0 <= value <= 36000:        # also refuses NaN
                raise ValueError
        if end < start or start < last - 0.01:
            raise ValueError
        last = start
        return start, end

    try:
        if type(timing["duration"]) not in (int, float) or not isinstance(timing["provider"], str):
            return False
        for scene, times in zip(script["scenes"], timing["scenes"], strict=True):
            _, end = span(times)
            if times["id"] != scene["id"] or times["pause_after"] != scene["pause_after"]:
                return False
            for sentence, spoken in zip(scene["sentences"], times["sentences"], strict=True):
                span(spoken)
                shown = [word for word, _ in split_tokens(sentence)]
                if spoken["text"] != " ".join(shown) or [w["text"] for w in spoken["words"]] != shown:
                    return False
                for word in spoken["words"]:
                    span(word)
            if not last <= end <= timing["duration"]:
                return False
    except (KeyError, TypeError, ValueError):
        return False
    return True


def load_timing(script: dict, build_dir: Path) -> dict:
    path = build_dir / "assets" / "timing.json"
    if not path.is_file():
        raise DeeptokError("There is no voice track yet. Run `python -m deeptok voice` first.")
    try:
        timing = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        timing = None
    if isinstance(timing, dict) and timing.get("script") != spoken_part(script):
        raise DeeptokError("The script changed after the voice track was made. Run `python -m deeptok voice` again.")
    if not _complete(timing, script):
        raise DeeptokError(f"{path} is damaged. Run `python -m deeptok voice` again.")
    # FFmpeg goes by the content, not the name: a playlist called voice.m4a could make it open other files.
    sound = path.parent / "voice.m4a"
    if not sound.is_file() or sound.open("rb").read(8)[4:] != b"ftyp":
        raise DeeptokError("The sound file voice.m4a is missing or damaged. Run `python -m deeptok voice` again.")
    return timing


def build(script: dict, build_dir: Path) -> float:
    """Writes the project and returns its length in seconds."""
    timing = load_timing(script, build_dir)
    duration = round(timing["duration"] + 0.05, 2)
    # A scene starts 0.15 s before its first word and ends when the next one starts.
    starts = [0.0] + [round(s["start"] - 0.15, 3) for s in timing["scenes"][1:]]
    slots = [round(end - start, 3) for start, end in zip(starts, [*starts[1:], duration])]

    folder = build_dir / "compositions"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.html"):
        old.unlink()
    for data, times, start, slot in zip(script["scenes"], timing["scenes"], starts, slots):
        scene = Scene({**data, "language": script["language"]}, times, start, slot, script["theme"])
        BUILDERS[data["type"]](scene, data)
        (folder / f"{scene.id}.html").write_text(scene.render(), encoding="utf-8")
    groups = caption_groups(script, timing)
    if groups:
        (folder / "captions.html").write_text(_captions(groups, duration, script["theme"]), encoding="utf-8")
    hosts = [(s["id"], start, slot) for s, start, slot in zip(script["scenes"], starts, slots)]
    (build_dir / "index.html").write_text(_index(script, hosts, duration, bool(groups)), encoding="utf-8")
    (build_dir / "hyperframes.json").write_text(json.dumps(
        {"$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
         "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"}}, indent=2), encoding="utf-8")
    fonts = build_dir / "assets" / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    for file in (ASSETS / "fonts").iterdir():
        shutil.copyfile(file, fonts / file.name)
    return duration
