"""Send a text to the AIOS Telegram chat. Reads the two keys from C:\\AIOS\\.env.

CLI: python notify.py <textfile>
"""
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ENV = Path(r"C:\AIOS\.env")
LIMIT = 4000  # Telegram caps a message at 4096 characters


def _env():
    values = {}
    for line in ENV.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip().startswith("TELEGRAM_"):
            values[key.strip()] = value.strip().strip("\"'")
    return values


def send(text):
    """True if Telegram accepted the message. Never raises, never prints the token."""
    try:
        env = _env()
        data = urllib.parse.urlencode({"chat_id": env["TELEGRAM_CHAT_ID"], "text": text[:LIMIT]}).encode()
        url = f"https://api.telegram.org/bot{env['TELEGRAM_BOT_TOKEN']}/sendMessage"
        with urllib.request.urlopen(url, data=data, timeout=20) as r:
            return r.status == 200
    except Exception as exc:  # the exception text may quote the URL, so print the type only
        print(f"telegram send failed: {type(exc).__name__}", file=sys.stderr)
        return False


if __name__ == "__main__":
    sys.exit(0 if send(Path(sys.argv[1]).read_text(encoding="utf-8")) else 1)
