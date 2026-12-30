"""Reads script.json and reports mistakes in plain words. docs/SCRIPT.md describes the format."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import DeeptokError
from .markup import split_tokens

THEME = {"background": "#0E1726", "panel": "#1F3864", "accent": "#C9A84C", "text": "#F5F0E8", "warning": "#E07A5F"}

# type -> (required fields, optional fields with their defaults)
SCENE_TYPES: dict[str, tuple[set[str], dict]] = {
    "title": ({"headline"}, {"kicker": "", "stamp": ""}),
    "number": ({"value"}, {"kicker": "", "prefix": "", "suffix": "", "label": ""}),
    "question": ({"options"}, {"hint": ""}),
    "compare": ({"left", "right"}, {"top": ""}),
    "term": ({"term"}, {"kicker": ""}),
    "myth": (set(), {"kicker": "", "stamp": "FALSE"}),
    "quote": (set(), {"label": "", "footer": ""}),
}
COMMON = {"id", "type", "sentences", "pause_after"}
DEFAULT_PAUSE = {"question": 2.6, "quote": 1.8}      # time to guess, time to let it sink in


def load(path: Path | str) -> dict:
    path = Path(path)
    if path.is_dir():
        path = path / "script.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise DeeptokError(f"Script not found: {path}") from None
    except UnicodeDecodeError:
        raise DeeptokError(f"{path} is not saved as UTF-8. Save it again with that encoding.") from None
    except RecursionError:
        raise DeeptokError(f"{path} is nested too deeply") from None
    except json.JSONDecodeError as e:
        raise DeeptokError(f"{path} is not valid JSON: line {e.lineno}, column {e.colno}: {e.msg}") from e
    return validate(data)


def validate(data: dict) -> dict:
    if not isinstance(data, dict):
        raise DeeptokError("The script must be a JSON object: { ... }")
    try:
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise DeeptokError("The script contains a number or a character that does not exist, such as NaN or half an emoji") from None
    unknown = set(data) - {"title", "language", "badge", "theme", "voice", "scenes"}
    if unknown:
        raise DeeptokError(f"Unknown field in the script: {', '.join(sorted(unknown))}")
    language = data.get("language", "en")
    if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2}", language):
        raise DeeptokError('"language" must be a two-letter code such as "en" or "de"')
    voice = data.get("voice", {"provider": "piper"})
    if not isinstance(voice, dict):
        raise DeeptokError('"voice" must be an object such as {"provider": "piper"}')
    for name in ("title", "badge"):
        _text(data, name, "The script")
    if not isinstance(data.get("theme", {}), dict):
        raise DeeptokError('"theme" must be an object such as {"accent": "#C9A84C"}')
    theme = {**THEME, **data.get("theme", {})}
    for name, colour in theme.items():
        if name not in THEME or not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(colour)):
            raise DeeptokError(f"theme: {name} = {colour!r}. Allowed are {', '.join(THEME)} with colours like #0E1726")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise DeeptokError('The script needs a list "scenes" with at least one scene')
    result = [_scene(scene, number) for number, scene in enumerate(scenes, 1)]
    ids = [s["id"] for s in result]
    double = {i for i in ids if ids.count(i) > 1}
    if double:
        raise DeeptokError(f"Scene id used twice: {', '.join(sorted(double))}")
    return {"title": str(data.get("title", "Untitled")), "language": language, "badge": str(data.get("badge", "")),
            "theme": theme, "voice": voice, "scenes": result}


def _text(part: dict, name: str, where: str) -> None:
    if name in part and not isinstance(part[name], str):
        raise DeeptokError(f'{where}: "{name}" must be text in quotation marks')


def _scene(scene: dict, number: int) -> dict:
    where = f"Scene {number}"
    if not isinstance(scene, dict) or not isinstance(scene.get("type"), str) or scene["type"] not in SCENE_TYPES:
        raise DeeptokError(f"{where}: \"type\" must be one of {', '.join(SCENE_TYPES)}")
    kind = scene["type"]
    where += f" ({kind})"
    required, optional = SCENE_TYPES[kind]
    missing = (required | {"sentences"}) - set(scene)
    if missing:
        raise DeeptokError(f"{where}: missing {', '.join(sorted(missing))}")
    unknown = set(scene) - COMMON - required - set(optional)
    if unknown:
        raise DeeptokError(f"{where}: unknown field {', '.join(sorted(unknown))}")
    sentences = scene["sentences"]
    if (not isinstance(sentences, list) or not sentences
            or not all(isinstance(s, str) and split_tokens(s) for s in sentences)):
        raise DeeptokError(f"{where}: \"sentences\" must be a list of texts")
    for name in (required | set(optional)) - {"options", "value", "left", "right"}:
        _text(scene, name, where)
    if kind == "myth" and len(sentences) != 2:
        raise DeeptokError(f"{where}: needs exactly two sentences, first the myth, then the truth")
    if kind == "question" and not (isinstance(scene["options"], list) and 2 <= len(scene["options"]) <= 4
                                     and all(isinstance(o, str) for o in scene["options"])):
        raise DeeptokError(f"{where}: needs two to four options, each a text")
    if kind == "number" and (isinstance(scene["value"], bool) or not isinstance(scene["value"], (int, float))
                             or abs(scene["value"]) > 1e15):
        raise DeeptokError(f"{where}: \"value\" must be a number up to 15 digits")
    if kind == "compare":
        for side in ("left", "right"):
            if not isinstance(scene[side], dict) or set(scene[side]) - {"title", "big", "note"} or "title" not in scene[side]:
                raise DeeptokError(f"{where}: \"{side}\" needs a title and may have big and note")
            for name in scene[side]:
                _text(scene[side], name, f"{where}, {side}")
    pause = scene.get("pause_after", DEFAULT_PAUSE.get(kind, 0))
    if isinstance(pause, bool) or not isinstance(pause, (int, float)) or not 0 <= pause <= 30:
        raise DeeptokError(f"{where}: \"pause_after\" must be between 0 and 30 seconds")
    scene_id = scene.get("id", f"s{number}")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", str(scene_id)) or scene_id in ("main", "captions", "root", "badge", "voice", "glow"):
        raise DeeptokError(f"{where}: the id {scene_id!r} is not allowed. Use lower-case letters, digits and hyphens")
    return {**optional, **scene, "id": scene_id, "pause_after": float(pause)}
