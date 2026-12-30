import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deeptok import env, net, providers  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """No real key, no real network, no real waiting. Returns the list of recorded waits."""
    for name in (*env.KEY_VARIABLES, "AZURE_SPEECH_REGION"):
        monkeypatch.delenv(name, raising=False)

    def no_network(request, **_):
        raise AssertionError(f"unexpected network access: {request}")
    waits: list[float] = []
    monkeypatch.setattr(net, "TRANSPORT", no_network)
    monkeypatch.setattr("urllib.request.urlopen", no_network)
    monkeypatch.setattr(net, "SLEEP", waits.append)
    return waits


class FakeLine:
    """Records every request and returns the prepared answers one after the other."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.fixture
def line(monkeypatch):
    def install(*answers):
        fake = FakeLine(*answers)
        monkeypatch.setattr(net, "TRANSPORT", fake)
        return fake
    return install


@pytest.fixture
def keys(monkeypatch):
    for name in env.KEY_VARIABLES:
        monkeypatch.setenv(name, "test-key-123")


def settings(provider, language="en", **extra):
    return providers.settings({"provider": provider, "voice_id": "voice-1", **extra}, language)
