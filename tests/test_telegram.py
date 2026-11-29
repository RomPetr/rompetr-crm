from __future__ import annotations

from types import SimpleNamespace

from pydantic import SecretStr

from webapp.services import telegram


def test_publish_passes_parse_mode_to_send_message(monkeypatch):
    calls: list[tuple[str, dict | None]] = []

    def fake_api(token, method, fields=None, files=None):
        calls.append((method, fields))
        if method == "getMe":
            return {"ok": True}
        return {"ok": True, "result": {"message_id": 7}}

    monkeypatch.setattr(
        telegram,
        "get_settings",
        lambda: SimpleNamespace(
            telegram_bot_token=SecretStr("token"),
            telegram_chat_id="@channel",
        ),
    )
    monkeypatch.setattr(telegram, "_api", fake_api)

    result = telegram.publish("<b>SOL/USDC</b>", None, parse_mode="HTML")

    assert result.ok
    assert result.external_id == "7"
    assert calls[-1] == (
        "sendMessage",
        {"chat_id": "@channel", "text": "<b>SOL/USDC</b>", "parse_mode": "HTML"},
    )
