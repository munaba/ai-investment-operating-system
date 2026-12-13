"""Providers/nine_router.py: request shape, response parsing and failures."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from Core.exceptions import ProviderError
from Providers import nine_router
from Providers.message import Message, MessageRole
from Providers.nine_router import NineRouterProvider

_MESSAGES = [Message(role=MessageRole.TOOL, content="hasil")]


@pytest.fixture(autouse=True)
def _no_env_config(monkeypatch):
    """Keep the machine's own NINE_ROUTER_* settings out of these tests."""
    monkeypatch.setattr(
        nine_router,
        "config",
        SimpleNamespace(get=lambda key, default=None: default, get_float=lambda key, default: default),
    )


class _Client:
    def __init__(self, status: int = 200, body: dict | None = None, error: Exception | None = None):
        self.response = SimpleNamespace(status_code=status, text="boom", json=lambda: body or {})
        self.error = error
        self.sent: dict = {}

    def post(self, url, **kwargs):
        self.sent = {"url": url, **kwargs}
        if self.error:
            raise self.error
        return self.response

    get = post


def _provider(client: _Client, api_key: str | None = None) -> NineRouterProvider:
    return NineRouterProvider(host="http://router.test/", model="m1", api_key=api_key, http_client=client)


def test_generate_sends_openai_payload_and_parses_reply():
    client = _Client(body={
        "choices": [{"message": {"content": "halo"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
    })
    reply = _provider(client, api_key="k").generate(_MESSAGES, temperature=0.1, max_output_tokens=7)

    assert client.sent["url"] == "http://router.test/v1/chat/completions"
    assert client.sent["headers"]["Authorization"] == "Bearer k"
    assert client.sent["json"] == {
        "model": "m1",
        "messages": [{"role": "user", "content": "hasil"}],
        "stream": False,
        "temperature": 0.1,
        "max_tokens": 7,
    }
    assert (reply.text, reply.finish_reason, reply.model) == ("halo", "stop", "m1")
    assert (reply.usage.input_tokens, reply.usage.output_tokens, reply.usage.total_tokens) == (3, 2, 5)


def test_no_authorization_header_without_api_key():
    client = _Client()
    reply = _provider(client).generate(_MESSAGES)

    assert "Authorization" not in client.sent["headers"]
    assert reply.text == ""


@pytest.mark.parametrize("client", [_Client(status=500), _Client(error=OSError("refused"))])
def test_failures_raise_in_generate_and_report_unhealthy(client):
    provider = _provider(client)

    with pytest.raises(ProviderError):
        provider.generate(_MESSAGES)
    assert provider.health_check() is False
    assert provider.last_health_check.healthy is False


def test_missing_model_is_rejected_on_connect():
    with pytest.raises(ProviderError, match="NINE_ROUTER_MODEL"):
        NineRouterProvider(http_client=_Client()).connect()
