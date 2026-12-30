# Deeptok

![Five moments of the example video](docs/example.png)

Turns a short text script into a narrated vertical video (1080 × 1920) for phones. Every headline, number and caption
appears at the moment the voice says it. It works with a free voice on your own computer, or with your own account at
ElevenLabs, Inworld, Cartesia or Azure.

## Features

- **One text file per video:** you write the sentences and pick a scene type. There are seven: title, question,
  number, comparison, term, myth and quote.
- **Word-synced captions:** the current word is highlighted. Where a sentence already stands large in the picture,
  there are no captions.
- **Pronunciation:** captions show `45`, the voice says `forty five`. Emphasis and pauses are translated for each
  speech service.
- **Listening check:** Whisper transcribes the finished voice track and compares it with your script, word by word.
  Loudness, tempo and unplanned silences are measured too.
- **Layout check:** finds text that overlaps, is cut off or is hard to read.
- **Saves money:** finished sentences are cached. After a change, only what changed is spoken again.

## Run it

You need:

- Windows, Linux (x86-64), or a Mac with an Apple chip and macOS 14 or later. Macs with an Intel chip are not supported.
- [Python](https://www.python.org/downloads/) 3.12, 3.13 or 3.14. Version 3.15 does not work yet, because a package for the
  free voice is missing.
- [Node.js](https://nodejs.org/) 22.19 or later
- [FFmpeg](https://ffmpeg.org/download.html) (on Windows: `winget install Gyan.FFmpeg`, then open a new terminal)

1. Download the code: **Code → Download ZIP**, then unpack it. Or clone the repository.
2. Open a terminal in that folder and install the free voice:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate          # macOS and Linux: source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

   If `python` is not found on macOS or Linux, write `python3` in the first line. If several versions are installed, name one, for example `py -3.14` on Windows or `python3.14`. If PowerShell refuses to run the
   activation script, run `Set-ExecutionPolicy -Scope Process RemoteSigned` first; it applies to this window only.

3. Make the example video. It needs no account and no key.

   ```bash
   python -m deeptok make examples/paper-folding
   ```

The video is `examples/paper-folding/build/video.mp4`. The first run downloads the voice (about 60 MB),
HyperFrames, and a Chrome for rendering (about 130 MB, 300 MB unpacked) into `.cache/deeptok` in your home folder.
After that, the 42-second example takes one to two minutes on a normal PC.

## Make your own video

Copy `examples/paper-folding/script.json` into a new folder and change the text. [docs/SCRIPT.md](docs/SCRIPT.md)
describes all fields.

| Command | What it does |
|---|---|
| `python -m deeptok make my-video` | Everything in one go |
| `python -m deeptok voice my-video` | Only the voice track. `--dry-run` counts the characters first |
| `python -m deeptok compose my-video` | Only the video project in `my-video/build`. It is written anew each time, so change the script, not the HTML |
| `python -m deeptok check my-video` | Layout check and listening check |
| `python -m deeptok render my-video` | Only the MP4, from an existing voice track |

The listening check needs one more package (`python -m pip install -r requirements-check.txt`) and downloads a Whisper
model of about 500 MB on first use. `--no-listen` checks only the layout.

## Use a paid voice

1. Copy `.env.example` to `.env` and enter your own key.
2. List the voices: `python -m deeptok voices elevenlabs --language en`
3. Put the id into `script.json`: `"voice": { "provider": "elevenlabs", "voice_id": "..." }`

If a key is missing, Deeptok says which one and sends nothing.

## Costs

Deeptok, the free voice, both checks and rendering cost nothing and run on your computer. Paid services charge by
character; the example has about 500. `--dry-run` shows the number before anything is sent.

## Limits

- One portrait format and one design with your own colors. No music, no pictures, no video clips yet.
- English and German are supported fully. Other languages with Latin letters work if you add a Piper voice
  ([how](docs/SCRIPT.md#voices)), but the listening check does not convert their numbers into words.
- Only ElevenLabs, Inworld and Cartesia return exact word times. For Piper and Azure they are estimated from the
  length of the words, which can be off by a few tenths of a second.
- The four paid services are tested with simulated answers only, not with live accounts. If one of them changed its
  interface, please open an issue.
- The first run needs an internet connection. On Linux, Chrome may also need system libraries.
- Nobody checks your facts. The voice is synthetic; many platforms want you to say so.

## Safe downloads

Everything Deeptok downloads has a fixed version and a checksum in this repository. If a file differs, it is not used
and the installation or Deeptok stops with a message. This covers the two default voices, the Whisper model, GSAP and Chrome
(`deeptok/downloads.py`), HyperFrames with all its packages (`deeptok/assets/hyperframes/package-lock.json`) and the
Python packages (`requirements*.txt`). Install scripts of the HyperFrames packages are
not run, and Python packages are only installed ready-made, never built. Chrome and HyperFrames are compared before they
are unpacked, not again on every start.

Not covered, because you install or choose them yourself: Python with pip, Node.js with npm, FFmpeg, other Piper voices, your own Whisper
model, and a Chrome that you set with `HYPERFRAMES_BROWSER_PATH`. The files are checked for changes, not for security
holes; pinned versions only get fixes when this repository is updated.

HyperFrames also creates the folder `.hyperframes` in your home folder with a random ID. Deeptok turns its usage
statistics off.

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

## Project layout

| Path | Contents |
|---|---|
| `deeptok/script.py`, `deeptok/markup.py` | Read and check the script; pronunciation, emphasis, pauses |
| `deeptok/providers/` | One module per speech service |
| `deeptok/voice.py` | Voice track and word times |
| `deeptok/compose.py` | Builds the scenes as HTML |
| `deeptok/listen.py`, `deeptok/render.py` | Listening check; layout check and rendering |

The picture is rendered by [HyperFrames](https://github.com/heygen-com/hyperframes).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bugs and ideas go to the issues.

## License

[MIT](LICENSE). Fonts and the tools that are downloaded have their own licenses: [THIRD_PARTY.md](THIRD_PARTY.md).
