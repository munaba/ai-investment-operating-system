"""ops/windows/notify.py: message length cap and no token in error output. No network."""

import importlib.util
import urllib.parse
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "ops" / "windows" / "notify.py"
_SPEC = importlib.util.spec_from_file_location("aios_job_notify", _PATH)
notify = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(notify)

TOKEN = "123:fake-token"


def _fake_env(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"TELEGRAM_BOT_TOKEN={TOKEN}\nTELEGRAM_CHAT_ID=1\n", encoding="utf-8")
    monkeypatch.setattr(notify, "ENV", env)


def test_message_is_cut_to_the_limit(monkeypatch, tmp_path):
    _fake_env(monkeypatch, tmp_path)
    sent = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(url, data, timeout):
        sent.update(urllib.parse.parse_qs(data.decode()))
        return Response()

    monkeypatch.setattr(notify.urllib.request, "urlopen", urlopen)

    assert notify.send("x" * 5000) is True
    assert len(sent["text"][0]) == 4000


def test_send_error_does_not_print_the_token(monkeypatch, tmp_path, capsys):
    _fake_env(monkeypatch, tmp_path)

    def urlopen(url, data, timeout):
        raise OSError(f"cannot open {url}")

    monkeypatch.setattr(notify.urllib.request, "urlopen", urlopen)

    assert notify.send("hello") is False
    out = capsys.readouterr()
    assert TOKEN not in out.out + out.err
    assert "OSError" in out.err
