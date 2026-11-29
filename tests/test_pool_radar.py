from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from webapp import cli
from webapp.services import pool_radar


def _mint(symbol: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "address": f"mint-{symbol}",
        "tags": [],
        "programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _pool(
    pool_id: str,
    symbol_a: str,
    symbol_b: str,
    *,
    tvl: float = 20_000_000,
    apr: float = 5.0,
) -> dict[str, Any]:
    return {
        "id": pool_id,
        "type": "Concentrated",
        "pooltype": ["Clmm"],
        "programId": "CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK",
        "feeRate": 0.0004,
        "tvl": tvl,
        "day": {
            "apr": apr,
            "feeApr": apr * 0.8,
            "rewardApr": [],
            "volume": 2_000_000,
        },
        "week": {"apr": apr, "volume": 14_000_000},
        "month": {"apr": apr, "volume": 60_000_000},
        "mintA": _mint(symbol_a),
        "mintB": _mint(symbol_b),
    }


def _rows() -> list[dict[str, Any]]:
    low_pairs = [
        ("SOL", "USDC"), ("SOL", "USDT"), ("SOL", "USD1"), ("SOL", "USDS"),
        ("SOL", "DAI"), ("SOL", "PYUSD"), ("SOL", "RAY"), ("SOL", "JUP"),
        ("SOL", "PYTH"), ("RAY", "JUP"), ("RAY", "PYTH"), ("JUP", "PYTH"),
    ]
    medium_pairs = [(f"M{index}", "USDC") for index in range(1, 13)]
    high_pairs = [(f"H{index}", f"H{index + 1}") for index in range(1, 24, 2)]
    rows: list[dict[str, Any]] = []
    for index, (symbol_a, symbol_b) in enumerate(low_pairs, 1):
        rows.append(_pool(f"low-{index}", symbol_a, symbol_b))
    for index, (symbol_a, symbol_b) in enumerate(medium_pairs, 1):
        rows.append(_pool(f"med-{index}", symbol_a, symbol_b))
    for index, (symbol_a, symbol_b) in enumerate(high_pairs, 1):
        rows.append(_pool(f"high-{index}", symbol_a, symbol_b))
    return rows


def _fake_fetch(*, dex: str, pages: int, page_size: int):
    rows = _rows()
    return rows, {
        "source": "raydium-api-v3",
        "pool_type": "concentrated",
        "pages": 1,
        "page_size": page_size,
        "pools_scanned": len(rows),
        "urls": ["https://api-v3.raydium.io/pools/info/list?poolType=concentrated"],
    }


def test_risk_tiers_and_scores():
    items, meta = pool_radar.build_items(_rows())
    by_pair = {item["pair"]: item for item in items}

    assert meta["pools_after_filter"] == 36
    assert by_pair["SOL/USDC"]["risk_tier"] == "low_risk"
    assert by_pair["SOL/USDC"]["risk_score"] == 24
    assert by_pair["M1/USDC"]["risk_tier"] == "med_risk"
    assert by_pair["M1/USDC"]["risk_score"] == 54
    assert by_pair["H1/H2"]["risk_tier"] == "high_risk"
    assert by_pair["H1/H2"]["risk_score"] == 69
    assert by_pair["SOL/USDC"]["token_a"] == {
        "symbol": "SOL", "mint": "mint-SOL", "class": "blue", "tags": [],
    }
    assert by_pair["SOL/USDC"]["token_b"] == {
        "symbol": "USDC", "mint": "mint-USDC", "class": "stable", "tags": [],
    }
    assert by_pair["SOL/USDC"]["radar_command"] == (
        "Start Pool Radar -SOL/USDC -low_risk -dex raydium-clmm -top 3"
    )
    assert by_pair["M1/USDC"]["radar_command"] == (
        "Start Pool Radar -M1/USDC -med_risk -dex raydium-clmm -top 3"
    )


def test_pair_orientation_keeps_mints_with_symbols():
    items, _ = pool_radar.build_items([_pool("lst-1", "SOL", "JitoSOL")])
    item = items[0]

    assert item["pair"] == "JitoSOL/SOL"
    assert item["token_a"]["symbol"] == "JitoSOL"
    assert item["token_a"]["mint"] == "mint-JitoSOL"
    assert item["token_a"]["class"] == "lst"
    assert item["token_b"]["symbol"] == "SOL"
    assert item["token_b"]["mint"] == "mint-SOL"
    assert item["token_b"]["class"] == "blue"
    assert "токен SOL вне белого списка" not in item["why_tier"]
    assert item["radar_command"].endswith("-dex raydium-clmm -top 3")


def test_search_pair_writes_json_markdown_and_telegram_text(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("webapp.services.pool_radar.fetch_pool_rows", _fake_fetch)

    result = pool_radar.search_pairs(out_root=tmp_path, seed="test-seed")

    assert result.json_path.exists()
    assert result.md_path.exists()
    assert result.text_path.exists()
    assert not list(result.out_dir.glob("ohlcv-*"))
    assert not list(result.out_dir.glob("chart-*"))

    payload = json.loads(result.json_path.read_text(encoding="utf-8"))
    assert payload["generation"] == 1
    assert payload["modifiers"] == {"dex": "raydium-clmm", "top": 3, "mode": "all"}
    assert len(payload["risk_categories"]) == 3
    assert [len(category["items"]) for category in payload["risk_categories"]] == [3, 3, 3]
    assert len({item["pair"] for item in payload["items"]}) == 9

    lines = payload["telegram_text"].splitlines()
    assert len(lines) == 10
    assert lines[0].startswith("🟢 Низкий риск:")
    assert lines[3].startswith("🟡 Средний риск:")
    assert lines[6].startswith("🔴 Высокий риск:")
    assert lines[0].split(": ", 1)[1].count(";") == 3
    assert "—" not in payload["telegram_text"]
    assert lines[-1] == "Источник: Raydium API v3"

    markdown = result.md_path.read_text(encoding="utf-8")
    assert "Низкий риск" in markdown
    assert "Средний риск" in markdown
    assert "Высокий риск" in markdown
    assert "ohlcv" not in markdown.lower()
    assert payload["telegram_text"] in markdown

    html_text = pool_radar.build_telegram_html(payload["telegram_text"])
    assert html_text.count("<b>") == 27


def test_build_telegram_html_bolds_pair_tvl_and_apr():
    text = (
        "🟢 Низкий риск: SOL/USDC; TVL $20.00M; APR 5.00%; "
        "https://www.geckoterminal.com/solana/pools/x?a=1&b=2\n"
        "ручная строка <b>"
    )

    html = pool_radar.build_telegram_html(text)

    first, second = html.splitlines()
    assert "<b>SOL/USDC</b>" in first
    assert "<b>TVL $20.00M</b>" in first
    assert "<b>APR 5.00%</b>" in first
    assert "a=1&amp;b=2" in first
    assert second == "ручная строка &lt;b&gt;"


def test_search_pair_does_not_repeat_pairs_before_cooldown(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("webapp.services.pool_radar.fetch_pool_rows", _fake_fetch)

    first = pool_radar.search_pairs(out_root=tmp_path, seed="first")
    second = pool_radar.search_pairs(out_root=tmp_path, seed="second")
    third = pool_radar.search_pairs(out_root=tmp_path, seed="third")

    first_pairs = {item["pair"] for item in first.payload["items"]}
    second_pairs = {item["pair"] for item in second.payload["items"]}
    third_pairs = {item["pair"] for item in third.payload["items"]}
    assert not first_pairs & second_pairs
    assert not first_pairs & third_pairs
    assert not second_pairs & third_pairs
    assert second.payload["generation"] == 2
    assert third.payload["generation"] == 3

    state = json.loads(
        (tmp_path / "state" / "search-pair-state.json").read_text(encoding="utf-8")
    )
    assert state["generation"] == 3
    for pair in first_pairs:
        record = state["pairs"][pair]
        assert record["last_generation"] == 1
        assert 5 <= record["cooldown"] <= 7


def test_search_pair_low_mode_only(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("webapp.services.pool_radar.fetch_pool_rows", _fake_fetch)

    result = pool_radar.search_pairs(
        out_root=tmp_path, mode="low_risk", seed="low-only"
    )

    assert [category["tier"] for category in result.payload["risk_categories"]] == ["low_risk"]
    assert len(result.payload["items"]) == 3
    assert len(result.payload["telegram_text"].splitlines()) == 4


def test_cli_accepts_human_spelling():
    assert cli._normalize_argv(["search", "pair", "--top", "3"]) == [
        "search-pair", "--top", "3",
    ]
    assert cli._normalize_argv(["search", "pairs"]) == ["search-pair"]
    assert cli._normalize_argv(["stats"]) == ["stats"]
