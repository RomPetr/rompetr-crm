#!/usr/bin/env python3
"""Render a clean SVG price chart from GeckoTerminal OHLCV JSON.

Usage:
    python -I render_chart.py --ohlcv ohlcv.json --out chart.svg \
        --pair SOL/USDC --tf 1h --source-url https://www.geckoterminal.com/solana/pools/<id>

Input formats accepted:
    {"data": {"attributes": {"ohlcv_list": [[ts, o, h, l, c, v], ...]}}}
    [[ts, o, h, l, c, v], ...]
    {"ohlcv_list": [[ts, o, h, l, c, v], ...]}

Only the Python standard library is used. The script prints a compact JSON
summary to stdout and writes the SVG to --out.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path


def load_candles(path: Path) -> list[list[float]]:
    with path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    if isinstance(raw, dict):
        data = raw.get("data")
        if isinstance(data, dict):
            attrs = data.get("attributes", {})
            candles = attrs.get("ohlcv_list")
        else:
            candles = raw.get("ohlcv_list")
    else:
        candles = raw

    if not isinstance(candles, list) or len(candles) < 2:
        raise ValueError("OHLCV list is missing or too short")

    cleaned: list[list[float]] = []
    for row in candles:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        try:
            ts = float(row[0])
            o, h, low, c = (float(row[i]) for i in range(1, 5))
            v = float(row[5]) if len(row) > 5 and row[5] is not None else 0.0
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (ts, o, h, low, c, v)):
            continue
        cleaned.append([ts, o, h, low, c, v])

    if len(cleaned) < 2:
        raise ValueError("No valid OHLCV rows")

    cleaned.sort(key=lambda r: r[0])
    return cleaned


def sparkline(values: list[float]) -> str:
    blocks = "▁▂▃▄▅▆▇█"
    lo, hi = min(values), max(values)
    if hi == lo:
        return blocks[0] * len(values)
    out = []
    for value in values:
        idx = int(round((value - lo) / (hi - lo) * (len(blocks) - 1)))
        out.append(blocks[max(0, min(idx, len(blocks) - 1))])
    return "".join(out)


def fmt_usd(value: float) -> str:
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1_000_000_000:
        return f"{sign}${value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"{sign}${value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"{sign}${value / 1_000:.1f}K"
    return f"{sign}${value:.2f}"


def fmt_price(value: float) -> str:
    if value == 0:
        return "0"
    if abs(value) >= 1000:
        return f"{value:,.2f}"
    if abs(value) >= 1:
        return f"{value:.4f}"
    if abs(value) >= 0.01:
        return f"{value:.6f}"
    return f"{value:.8f}"


def fmt_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def make_svg(candles: list[list[float]], pair: str, tf: str, source_url: str) -> str:
    width, height = 960, 440
    left, right, top, bottom = 72, 28, 64, 58
    plot_w = width - left - right
    plot_h = height - top - bottom

    closes = [r[4] for r in candles]
    highs = [r[2] for r in candles]
    lows = [r[3] for r in candles]
    volumes = [r[5] for r in candles]

    lo, hi = min(lows), max(highs)
    if hi == lo:
        hi = lo + max(abs(lo) * 0.01, 1e-12)
    pad = (hi - lo) * 0.08
    lo -= pad
    hi += pad

    def x_at(i: int) -> float:
        return left + (i / (len(candles) - 1)) * plot_w

    def y_at(price: float) -> float:
        return top + (hi - price) / (hi - lo) * plot_h

    line_points = " ".join(f"{x_at(i):.2f},{y_at(c):.2f}" for i, c in enumerate(closes))
    area_points = (
        f"{left:.2f},{top + plot_h:.2f} "
        + line_points
        + f" {left + plot_w:.2f},{top + plot_h:.2f}"
    )

    grid_lines = []
    for step in range(5):
        frac = step / 4
        y = top + frac * plot_h
        price = hi - frac * (hi - lo)
        grid_lines.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            f'stroke="#1e293b" stroke-width="1"/>'
        )
        grid_lines.append(
            f'<text x="{left - 10}" y="{y + 4:.1f}" fill="#94a3b8" '
            f'font-size="11" text-anchor="end">{html.escape(fmt_price(price))}</text>'
        )

    first_ts = fmt_ts(candles[0][0])
    last_ts = fmt_ts(candles[-1][0])
    change = (closes[-1] / closes[0] - 1) * 100 if closes[0] else 0.0
    change_color = "#22c55e" if change >= 0 else "#ef4444"
    total_volume = sum(volumes)

    title = html.escape(f"{pair} · {tf} · Raydium")
    subtitle = html.escape(
        f"{len(candles)} свечей · {first_ts} → {last_ts} · "
        f"изменение {change:+.2f}% · объём {fmt_usd(total_volume)}"
    )
    safe_source = html.escape(source_url, quote=True)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0.02"/>
    </linearGradient>
  </defs>
  <rect width="{width}" height="{height}" fill="#0f172a"/>
  <text x="{left}" y="30" fill="#e2e8f0" font-size="20" font-family="Arial, sans-serif" font-weight="700">{title}</text>
  <text x="{left}" y="50" fill="#94a3b8" font-size="12" font-family="Arial, sans-serif">{subtitle}</text>
  {''.join(grid_lines)}
  <polygon points="{area_points}" fill="url(#area)"/>
  <polyline points="{line_points}" fill="none" stroke="#38bdf8"
    stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>
  <circle cx="{x_at(len(candles) - 1):.2f}" cy="{y_at(closes[-1]):.2f}" r="4" fill="{change_color}"/>
  <text x="{left}" y="{height - 26}" fill="#64748b" font-size="11"
    font-family="Arial, sans-serif">{first_ts}</text>
  <text x="{left + plot_w}" y="{height - 26}" fill="#64748b" font-size="11"
    font-family="Arial, sans-serif" text-anchor="end">{last_ts}</text>
  <text x="{left}" y="{height - 8}" fill="#475569" font-size="10"
    font-family="Arial, sans-serif">Source: {safe_source}</text>
</svg>
"""


def main() -> int:
    # Windows consoles may default to cp1251; the sparkline needs UTF-8.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

    parser = argparse.ArgumentParser(description="Render GeckoTerminal OHLCV JSON to SVG")
    parser.add_argument("--ohlcv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pair", required=True)
    parser.add_argument("--tf", default="1h")
    parser.add_argument("--source-url", default="")
    args = parser.parse_args()

    try:
        candles = load_candles(args.ohlcv)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1

    closes = [r[4] for r in candles]
    highs = [r[2] for r in candles]
    lows = [r[3] for r in candles]
    volumes = [r[5] for r in candles]

    summary = {
        "ok": True,
        "pair": args.pair,
        "timeframe": args.tf,
        "candles": len(candles),
        "from_ts": int(candles[0][0]),
        "to_ts": int(candles[-1][0]),
        "open": closes[0],
        "high": max(highs),
        "low": min(lows),
        "close": closes[-1],
        "change_pct": round((closes[-1] / closes[0] - 1) * 100, 4) if closes[0] else None,
        "volume_usd": round(sum(volumes), 2),
        "sparkline": sparkline(closes),
        "source_url": args.source_url or None,
        "svg": str(args.out),
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        make_svg(candles, args.pair, args.tf, args.source_url or "GeckoTerminal"),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
