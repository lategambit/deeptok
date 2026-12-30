# Contributing

Bug reports, ideas and pull requests are welcome, in English or German.

## Set up

You need Python 3.12, 3.13 or 3.14 and [FFmpeg](https://ffmpeg.org/download.html).

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS and Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests need no key and send nothing: the speech services are replaced by simulated answers. Tests that need
FFmpeg are skipped if it is missing.

## Before you open a pull request

- For anything larger than a small fix, open an issue first so we can agree on the approach.
- Run `python -m pytest`. If you changed what the video looks like, also run
  `python -m deeptok make examples/paper-folding` and `python -m deeptok check examples/paper-folding --no-listen`,
  and add a picture to the pull request.
- Only add text, fonts, pictures or sounds that you made yourself or that have a free license, and name the source.
- Never commit keys, `.env` or the `build` folder.
- Start other programs only through `deeptok/programs.py`. It keeps keys and programs from video folders out.
- Everything that is downloaded needs a fixed version and a checksum. Files belong in `deeptok/downloads.py`. For Python
  packages, change the `.in` file and run
  `uv pip compile --universal --generate-hashes --only-binary :all: --emit-build-options --python-version 3.12 requirements.in -o requirements.txt` (the same for
  `-check` and `-dev`, with `-c requirements.txt`). Then check that they install on every system and Python version in the README:
  `pip install --dry-run --ignore-installed --only-binary :all: --platform ... --python-version ... --target x -r ...`

## A new speech service

Add a module in `deeptok/providers/` with the interface described in `deeptok/providers/__init__.py`, list it
there, add its key to `KEY_VARIABLES` in `deeptok/env.py` and to `.env.example`, and test the request it would send.
