from __future__ import annotations

import urllib.request

from webapp.services import images, net


def test_urlopen_without_proxy_uses_default(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=0):
        calls.append((request, timeout))
        return "response"

    monkeypatch.setattr(net.urllib.request, "urlopen", fake_urlopen)
    assert net.urlopen("https://example.test", timeout=5) == "response"
    assert calls == [("https://example.test", 5)]


def test_urlopen_with_proxy_builds_opener(monkeypatch):
    captured = {}

    class FakeOpener:
        def open(self, request, timeout=0):
            captured["timeout"] = timeout
            return "proxied"

    def fake_build_opener(*handlers):
        captured["handlers"] = handlers
        return FakeOpener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_build_opener)
    request = urllib.request.Request("https://example.test")
    result = net.urlopen(request, timeout=7, proxy="http://127.0.0.1:3128")
    assert result == "proxied"
    assert captured["timeout"] == 7
    handler = captured["handlers"][0]
    assert isinstance(handler, urllib.request.ProxyHandler)
    assert handler.proxies == {
        "http": "http://127.0.0.1:3128",
        "https": "http://127.0.0.1:3128",
    }


def test_images_request_uses_proxy(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"data": [{"b64_json": "iVBORw0KGgo="}]}'

    def fake_urlopen(request, *, timeout, proxy=""):
        captured["url"] = request.full_url
        captured["proxy"] = proxy
        return FakeResponse()

    monkeypatch.setattr("webapp.services.net.urlopen", fake_urlopen)
    raw = images._request(
        "https://api.proxyapi.ru/v1/images/generations",
        {"model": "test"},
        "key",
        proxy="http://127.0.0.1:3128",
    )
    assert raw == b"\x89PNG\r\n\x1a\n"
    assert captured["proxy"] == "http://127.0.0.1:3128"
