"""API keys come from environment variables or from a .env file. They are never written or printed."""
from __future__ import annotations

import os
from pathlib import Path

from . import DeeptokError

# Every variable that can hold a secret. redact() removes their values from error messages.
KEY_VARIABLES = ("ELEVENLABS_API_KEY", "INWORLD_API_KEY", "CARTESIA_API_KEY", "AZURE_SPEECH_KEY")


# Nothing else is taken from .env: a file from somebody else must not change PATH, proxies and the like.
DOTENV_VARIABLES = (*KEY_VARIABLES, "AZURE_SPEECH_REGION")


def load_dotenv(path: Path | str = ".env") -> None:
    """Reads NAME=value lines. Variables that are already set in the environment win."""
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name in DOTENV_VARIABLES and value and not os.environ.get(name):
            os.environ[name] = value


def require_key(variable: str, provider: str) -> str:
    value = os.environ.get(variable, "").strip()
    if not value:
        raise DeeptokError(
            f"{provider} needs an API key, but {variable} is not set. Copy .env.example to .env and "
            f"put your own key there, or set the environment variable. "
            f"The free voice needs no key: --provider piper")
    if not (value.isascii() and value.isprintable()):
        raise DeeptokError(f"{variable} contains a line break or a special character. Copy the key again.")
    return value


def redact(text: str) -> str:
    for variable in KEY_VARIABLES:
        value = os.environ.get(variable, "").strip()
        if len(value) >= 6:
            text = text.replace(value, "***")
    return text
