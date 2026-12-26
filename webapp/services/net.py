from __future__ import annotations

import urllib.request
from typing import Any


def urlopen(
    request: urllib.request.Request | str,
    *,
    timeout: float,
    proxy: str = "",
) -> Any:
    """Открыть URL; пустой proxy — напрямую, иначе через HTTP-прокси."""
    value = (proxy or "").strip()
    if not value:
        return urllib.request.urlopen(request, timeout=timeout)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": value, "https": value})
    )
    return opener.open(request, timeout=timeout)
