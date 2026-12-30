"""Command line: python -m deeptok <command> <script.json>"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import DeeptokError, __version__, compose, env, listen, providers, render, script, voice


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="deeptok", description="Turns a script into a narrated vertical video.")
    p.add_argument("--version", action="version", version=__version__)
    commands = p.add_subparsers(dest="command", required=True, metavar="command")

    def command(name: str, text: str) -> argparse.ArgumentParser:
        c = commands.add_parser(name, help=text, description=text)
        c.add_argument("script", type=Path, help="script.json, or the folder that contains it")
        return c

    make = command("make", "voice, compose and render in one go")
    speak = command("voice", "speak the script: build/assets/voice.m4a and timing.json")
    command("compose", "build the video project in build/")
    check = command("check", "check the layout and listen to the voice track")
    draw = command("render", "render the video from an existing voice track")
    for c in (make, speak):
        c.add_argument("--provider", choices=list(providers.PROVIDERS), help="use another voice than the script")
        c.add_argument("--voice-id", help="voice id for --provider")
        c.add_argument("--dry-run", action="store_true", help="only count the characters; nothing is sent or written")
    for c in (make, draw):
        c.add_argument("--output", type=Path, help="default: build/video.mp4")
        c.add_argument("--quality", choices=["draft", "looks", "delivery"], default="looks")
        c.add_argument("--workers", default="auto", help="parallel Chrome processes (default: auto)")
    check.add_argument("--no-listen", action="store_true", help="only the layout, without Whisper")
    check.add_argument("--no-layout", action="store_true", help="only the voice track, without Chrome")
    check.add_argument("--model", default="small", help="small (default), or the folder of your own faster-whisper model")

    v = commands.add_parser("voices", help="list the voices of a speech service",
                            description="Lists the voices of a speech service. Free, but needs your key.")
    v.add_argument("provider", choices=list(providers.PROVIDERS))
    v.add_argument("--language", default="en")
    return p


def _build_dir(path: Path) -> Path:
    """The folder for all generated files. A build folder from somebody else could contain links, and
    writing or copying through a link would reach files outside the project."""
    build = (path if path.is_dir() else path.parent).resolve() / "build"
    entries = [build, *(Path(root) / name for root, folders, files in os.walk(build) for name in folders + files)]
    for entry in entries:
        if entry.is_symlink() or entry.is_junction():
            raise DeeptokError(f"{entry} is a link to another place. Delete the build folder and try again.")
    return build


def _speak(args, data: dict) -> bool:
    """Returns False after a dry run."""
    if args.provider and args.provider != data["voice"].get("provider", "piper"):
        data["voice"] = {"provider": args.provider}       # settings of another service do not fit
    if args.voice_id:
        data["voice"] = {**data["voice"], "voice_id": args.voice_id}
    name = data["voice"].get("provider", "piper")
    paid = providers.get(name).PAID
    print(f"Voice: {name}, {voice.count(data)} characters" + (" (charged by the service)" if paid else " (free)"))
    if args.dry_run:
        return False
    voice.build(data, _build_dir(args.script))
    return True


def _compose(args, data: dict) -> None:
    build = _build_dir(args.script)
    length = compose.build(data, build)
    print(f"Project: {build} ({length:.1f} s)")


def _render(args) -> None:
    build = _build_dir(args.script)
    output = (args.output or build / "video.mp4").resolve()
    render.render(build, output, args.quality, args.workers)
    print(f"Video: {output}")


def _check(args, data: dict) -> int:
    build, problems = _build_dir(args.script), []
    if not args.no_layout:
        report = render.check(build)
        print(f"Layout: {len(report['errors'])} errors, {report['warnings']} warnings")
        problems += report["errors"] or ([] if report["ok"] else ["the layout check failed"])
    if not args.no_listen:
        timing = compose.load_timing(data, build)
        if timing["provider"] == "silent":
            print("Voice: skipped, the track is silent")
        else:
            result = listen.check(data, timing, build / "assets" / "voice.m4a", args.model)
            print(f"Voice: {result['word_errors']:.1%} word errors, {result['loudness']} LUFS, "
                  f"peak {result['true_peak']} dBTP, {result['tempo']} words per second")
            for d in result["differences"]:
                print(f"  {d['kind']}: script {d['expected']!r}, heard {d['heard']!r}")
            problems += result["problems"]
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print("Check passed" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):            # Windows consoles are not always UTF-8
            stream.reconfigure(errors="replace", line_buffering=True)
    args = _parser().parse_args(argv)
    try:
        env.load_dotenv()
        if args.command == "voices":
            settings = providers.settings({"provider": args.provider}, args.language)
            for v in providers.get(args.provider).list_voices(settings, args.language):
                print(f"{v['id']}\t{v['name']}\t{v['gender']}")
            return 0
        data = script.load(args.script)
        if args.command in ("make", "voice") and not _speak(args, data):
            return 0
        # HyperFrames runs the pages in Chrome. Pages that are already in build/ may come from somebody else,
        # so they are always written anew from the checked script.
        if args.command != "voice":
            _compose(args, data)
        if args.command in ("make", "render"):
            _render(args)
        return _check(args, data) if args.command == "check" else 0
    except DeeptokError as e:
        print(f"Error: {env.redact(str(e))}", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired as e:
        print(f"Error: a step took longer than {e.timeout:.0f} seconds and was stopped.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
