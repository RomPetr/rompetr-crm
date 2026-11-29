from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape as html_escape
from pathlib import Path
from typing import Any

from webapp.config import get_settings

RAYDIUM_API = "https://api-v3.raydium.io"
DEX_POOL_TYPES = {
    "raydium": "standard",
    "raydium-clmm": "concentrated",
    "all": "all",
}
RISK_TIERS = ("low_risk", "med_risk", "high_risk")
RISK_LABELS = {
    "low_risk": "Низкий риск",
    "med_risk": "Средний риск",
    "high_risk": "Высокий риск",
}
RISK_EMOJI = {
    "low_risk": "🟢",
    "med_risk": "🟡",
    "high_risk": "🔴",
}
COOLDOWN_MIN = 5
COOLDOWN_MAX = 7
TVL_FLOOR_USD = 100_000
PAGE_SIZE = 100
INITIAL_PAGES = 4
MAX_PAGES = 8
STATE_SCHEMA = "crypto-pool-radar-search-pair-state/v1"
OUTPUT_SCHEMA = "crypto-pool-radar-search-pair/v1"

STABLES = {
    "USDC", "USDT", "USD1", "USDS", "DAI", "PYUSD", "FDUSD", "USDe",
    "sUSDe", "USDY", "USX", "USDv", "EURC",
}
BLUE = {"SOL", "WSOL", "RAY", "JUP", "PYTH"}
LST = {"JitoSOL", "mSOL", "hSOL", "bSOL", "jupSOL", "INF", "laineSOL", "vSOL", "stSOL"}
RWA = {"NVDAx", "TSLAx", "SPYx", "QQQx", "GOOGLx", "CRCLx", "SPCXx", "XYL", "XPTY"}
YIELD_STABLE = {"USDY", "USDe", "sUSDe"}
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
QUOTE_PRIORITY = [
    "USDC", "USDT", "USD1", "USDS", "DAI", "PYUSD", "FDUSD",
    "USDY", "USX", "USDv", "EURC", "SOL", "WSOL",
]
ASSET_RISK = {
    ("stable", "stable"): 0,
    ("blue", "stable"): 15,
    ("lst", "stable"): 18,
    ("blue", "blue"): 20,
    ("lst", "blue"): 20,
    ("lst", "lst"): 25,
    ("rwa", "stable"): 35,
    ("rwa", "blue"): 40,
    ("rwa", "lst"): 55,
    ("rwa", "rwa"): 55,
    ("long", "stable"): 45,
    ("long", "blue"): 50,
    ("long", "lst"): 50,
    ("long", "rwa"): 55,
    ("long", "long"): 60,
}
ASSET_RISK_BY_CLASS = {frozenset(pair): value for pair, value in ASSET_RISK.items()}


class PoolRadarError(RuntimeError):
    pass


@dataclass(frozen=True)
class SearchPairResult:
    out_dir: Path
    json_path: Path
    md_path: Path
    text_path: Path
    payload: dict[str, Any]


def _float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_json(url: str, timeout: int = 30) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "rompetr-crm-pool-radar/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise PoolRadarError(f"Raydium API: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PoolRadarError(f"Raydium API недоступен: {exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PoolRadarError(f"Raydium API вернул не JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise PoolRadarError("Raydium API вернул неожиданный ответ")
    return payload


def fetch_pool_rows(
    *, dex: str = "raydium-clmm", pages: int = INITIAL_PAGES, page_size: int = PAGE_SIZE
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if dex not in DEX_POOL_TYPES:
        raise PoolRadarError(f"Неизвестный DEX: {dex}")
    pool_type = DEX_POOL_TYPES[dex]
    rows: list[dict[str, Any]] = []
    urls: list[str] = []
    for page in range(1, pages + 1):
        query = urllib.parse.urlencode(
            {
                "poolType": pool_type,
                "poolSortField": "liquidity",
                "sortType": "desc",
                "pageSize": page_size,
                "page": page,
            }
        )
        url = f"{RAYDIUM_API}/pools/info/list?{query}"
        payload = _get_json(url)
        if payload.get("success") is not True:
            raise PoolRadarError(f"Raydium API: {payload.get('msg') or 'success=false'}")
        data = payload.get("data")
        batch = data.get("data") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            raise PoolRadarError("Raydium API: в ответе нет списка пулов")
        rows.extend(row for row in batch if isinstance(row, dict))
        urls.append(url)
        if len(batch) < page_size:
            break
    return rows, {
        "source": "raydium-api-v3",
        "pool_type": pool_type,
        "pages": len(urls),
        "page_size": page_size,
        "pools_scanned": len(rows),
        "urls": urls,
    }


def _reward_apr(day: dict[str, Any]) -> float:
    total = 0.0
    for item in day.get("rewardApr") or []:
        if isinstance(item, (int, float)):
            total += float(item)
        elif isinstance(item, dict):
            total += _float(item.get("apr"))
    return round(total, 6)


def _apr_or_none(value: Any, apr24: float) -> float | None:
    if value is None:
        return None
    result = _float(value)
    if result == 0 and apr24 > 0:
        return None
    return result


def _display_symbol(symbol: str) -> str:
    return "SOL" if symbol in {"SOL", "WSOL"} else symbol


def _classify_token(mint: dict[str, Any], official: list[str]) -> str:
    symbol = str(mint.get("symbol") or "?")
    upper = symbol.upper()
    if "Stables" in official:
        return "stable"
    if symbol in STABLES or upper.startswith("USD") or upper.endswith("USD"):
        return "stable"
    if symbol in BLUE:
        return "blue"
    if symbol in LST:
        return "lst"
    if symbol in RWA:
        return "rwa"
    if "LSTs" in official:
        return "lst"
    if "RWA" in official:
        return "rwa"
    return "long"


def _asset_risk_for(class_a: str, class_b: str) -> int:
    return ASSET_RISK_BY_CLASS.get(frozenset((class_a, class_b)), 60)


def _pair_swap(mint_a: dict[str, Any], mint_b: dict[str, Any]) -> bool:
    """Нужно ли поставить mintB слева, чтобы quote-токен оказался справа."""
    symbol_a = _display_symbol(str(mint_a.get("symbol") or "?"))
    symbol_b = _display_symbol(str(mint_b.get("symbol") or "?"))
    index_a = QUOTE_PRIORITY.index(symbol_a) if symbol_a in QUOTE_PRIORITY else None
    index_b = QUOTE_PRIORITY.index(symbol_b) if symbol_b in QUOTE_PRIORITY else None
    if index_a is not None and index_b is not None:
        return index_a < index_b
    if index_a is not None:
        return True
    return False


def _dex_modifier(pool_type: str, is_amm_v4: bool, pooltype: list[str]) -> str:
    if pool_type == "Concentrated":
        return "raydium-clmm"
    if is_amm_v4 or "Cpmm" in pooltype:
        return "raydium"
    return "all"


def _dex_label(row: dict[str, Any]) -> tuple[str, str, bool]:
    pooltype = row.get("pooltype") or []
    if not isinstance(pooltype, list):
        pooltype = []
    if row.get("type") == "Concentrated" or "Clmm" in pooltype:
        return "Raydium CLMM", "Concentrated", False
    if "Amm" in pooltype or str(row.get("programId", "")).startswith("675kPX"):
        return "Raydium AMM v4", "Standard", True
    if "Cpmm" in pooltype:
        return "Raydium CPMM", "Standard", False
    return "Raydium Standard", "Standard", False


def _why_tier(
    *,
    class_a: str,
    class_b: str,
    flags: list[str],
    pool_type: str,
    tvl: float,
    long_symbols: list[str],
) -> str:
    if class_a == "stable" and class_b == "stable":
        reasons = ["стейбл-пара"]
    elif long_symbols:
        reasons = [f"токен {long_symbols[0]} вне белого списка"]
    elif "rwa" in {class_a, class_b}:
        reasons = ["RWA-пул: риск эмитента и погашения"]
    elif "lst" in {class_a, class_b}:
        reasons = ["LST-пара"]
    else:
        reasons = ["голубые фишки"]
    if pool_type == "Concentrated":
        reasons.append("CLMM: риск выхода цены из диапазона")
    if "deprecated_amm_v4" in flags:
        reasons.append("устаревший AMM v4")
    if "symbol_collision" in flags:
        reasons.append("несколько токенов с тем же символом")
    if "low_turnover" in flags:
        reasons.append("низкий оборот")
    if "apr_outlier" in flags:
        reasons.append("APR-выброс")
    elif "high_yield" in flags:
        reasons.append("высокий APR не гарантирован")
    if tvl >= 20_000_000:
        reasons.append("крупный TVL")
    return "; ".join(reasons) + "."


def build_items(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    filtered: dict[str, dict[str, Any]] = {}
    dropped = 0
    for row in rows:
        pool_id = str(row.get("id") or "")
        mint_a = row.get("mintA")
        mint_b = row.get("mintB")
        if not pool_id or not isinstance(mint_a, dict) or not isinstance(mint_b, dict):
            dropped += 1
            continue
        if not mint_a.get("symbol") or not mint_b.get("symbol"):
            dropped += 1
            continue
        if _float(row.get("tvl")) < TVL_FLOOR_USD:
            dropped += 1
            continue
        filtered[pool_id] = row

    symbols: dict[str, set[str]] = {}
    for row in filtered.values():
        for mint in (row.get("mintA") or {}, row.get("mintB") or {}):
            symbols.setdefault(str(mint.get("symbol") or "?"), set()).add(
                str(mint.get("address") or "")
            )
    collisions = {symbol for symbol, mints in symbols.items() if len(mints) > 1}

    items: list[dict[str, Any]] = []
    for row in filtered.values():
        pooltype = row.get("pooltype") or []
        if not isinstance(pooltype, list):
            pooltype = []
        mint_a = row.get("mintA") or {}
        mint_b = row.get("mintB") or {}
        swap = _pair_swap(mint_a, mint_b)
        left_mint, right_mint = (mint_b, mint_a) if swap else (mint_a, mint_b)
        class_a = _classify_token(left_mint, pooltype)
        class_b = _classify_token(right_mint, pooltype)
        symbol_a = _display_symbol(str(left_mint.get("symbol") or "?"))
        symbol_b = _display_symbol(str(right_mint.get("symbol") or "?"))
        sides = (
            (left_mint, class_a, symbol_a),
            (right_mint, class_b, symbol_b),
        )
        flags: list[str] = []

        asset = _asset_risk_for(class_a, class_b)
        if "long" in {class_a, class_b}:
            flags.append("unverified_token")
        for mint, token_class, _ in sides:
            symbol = str(mint.get("symbol") or "?")
            if symbol in YIELD_STABLE:
                asset += 3
            if token_class in {"long", "rwa"}:
                tags = mint.get("tags") or []
                if "hasFreeze" in tags and "freeze_authority" not in flags:
                    asset += 5
                    flags.append("freeze_authority")
                if mint.get("programId") == TOKEN_2022 and "token_2022" not in flags:
                    asset += 5
                    flags.append("token_2022")
        asset = min(asset, 60)

        dex, pool_type, is_amm_v4 = _dex_label(row)
        dex_modifier = _dex_modifier(pool_type, is_amm_v4, pooltype)
        if is_amm_v4:
            flags.append("deprecated_amm_v4")
        if pool_type == "Concentrated":
            flags.append("concentrated_liquidity")
        if "Stables" in pooltype:
            flags.append("stable_pool")
        if "LSTs" in pooltype:
            flags.append("lst_pool")
        if "RWA" in pooltype:
            flags.append("rwa_pool")

        tvl = _float(row.get("tvl"))
        day = row.get("day") or {}
        week = row.get("week") or {}
        month = row.get("month") or {}
        if not isinstance(day, dict):
            day = {}
        if not isinstance(week, dict):
            week = {}
        if not isinstance(month, dict):
            month = {}
        apr24 = _float(day.get("apr"))
        apr7 = _apr_or_none(week.get("apr"), apr24)
        apr30 = _apr_or_none(month.get("apr"), apr24)
        fee_apr = _float(day.get("feeApr"))
        reward_apr = _reward_apr(day)
        volume24 = _float(day.get("volume"))
        volume7 = _float(week.get("volume"))
        volume30 = _float(month.get("volume"))
        turnover = volume24 / tvl if tvl > 0 else None

        pool_risk = 0.0
        if tvl >= 50_000_000:
            pool_risk += 0
        elif tvl >= 20_000_000:
            pool_risk += 1
        elif tvl >= 10_000_000:
            pool_risk += 2
        elif tvl >= 3_000_000:
            pool_risk += 5
        elif tvl >= 1_000_000:
            pool_risk += 9
        elif tvl >= 250_000:
            pool_risk += 14
        else:
            pool_risk += 18

        pool_risk += 15 if is_amm_v4 else (8 if pool_type == "Concentrated" else 0)

        if apr24 <= 10:
            pool_risk += 0
        elif apr24 <= 25:
            pool_risk += 2
        elif apr24 <= 50:
            pool_risk += 5
        elif apr24 <= 100:
            pool_risk += 8
        elif apr24 <= 500:
            pool_risk += 12
        else:
            pool_risk += 15
            flags.append("apr_outlier")

        share = reward_apr / apr24 if apr24 > 0 else 0
        if share > 0.8:
            pool_risk += 5
            flags.append("reward_dependent")
        elif share > 0.5:
            pool_risk += 3
            flags.append("reward_dependent")

        if turnover is None or turnover < 0.005:
            pool_risk += 6
            if turnover is not None:
                flags.append("low_turnover")
        elif turnover < 0.02:
            pool_risk += 3
        elif turnover <= 1.0:
            pool_risk += 0
        elif turnover <= 3.0:
            pool_risk += 2
        else:
            pool_risk += 4
            flags.append("hot_turnover")

        if apr30 is not None and apr30 > 0 and apr24 > 2 * apr30 and apr24 > 20:
            pool_risk += 4
            flags.append("apr_spike")

        pool_risk = min(pool_risk, 40)
        score = int(round(min(asset + pool_risk, 100)))

        if apr24 > 100 and "high_yield" not in flags:
            flags.append("high_yield")
        if apr24 > 1000 or "apr_outlier" in flags:
            score = max(score, 60)
        if is_amm_v4:
            score = max(score, 20)

        if score <= 19:
            tier = "no_risk"
        elif score <= 39:
            tier = "low_risk"
        elif score <= 59:
            tier = "med_risk"
        else:
            tier = "high_risk"

        for symbol in (symbol_a, symbol_b):
            if symbol in collisions and "symbol_collision" not in flags:
                flags.append("symbol_collision")

        long_symbols = [
            symbol
            for _, token_class, symbol in sides
            if token_class == "long"
        ]
        item = {
            "pool_id": str(row.get("id")),
            "pair": f"{symbol_a}/{symbol_b}",
            "dex": dex,
            "dex_modifier": dex_modifier,
            "pool_type": pool_type,
            "fee_tier_pct": round(_float(row.get("feeRate")) * 100, 6),
            "tvl_usd": round(tvl, 2),
            "apr_24h_pct": round(apr24, 4),
            "apr_7d_pct": None if apr7 is None else round(apr7, 4),
            "apr_30d_pct": None if apr30 is None else round(apr30, 4),
            "fee_apr_24h_pct": round(fee_apr, 4),
            "reward_apr_24h_pct": round(reward_apr, 4),
            "volume_24h_usd": round(volume24, 2),
            "volume_7d_usd": round(volume7, 2),
            "volume_30d_usd": round(volume30, 2),
            "turnover_24h": None if turnover is None else round(turnover, 6),
            "risk_tier": tier,
            "risk_score": score,
            "risk_flags": flags,
            "why_tier": _why_tier(
                class_a=class_a,
                class_b=class_b,
                flags=flags,
                pool_type=pool_type,
                tvl=tvl,
                long_symbols=long_symbols,
            ),
            "token_a": {
                "symbol": symbol_a,
                "mint": str(left_mint.get("address") or ""),
                "class": class_a,
                "tags": left_mint.get("tags") or [],
            },
            "token_b": {
                "symbol": symbol_b,
                "mint": str(right_mint.get("address") or ""),
                "class": class_b,
                "tags": right_mint.get("tags") or [],
            },
            "links": {
                "geckoterminal_pool": (
                    f"https://www.geckoterminal.com/solana/pools/{row.get('id')}"
                ),
                "raydium_add_liquidity": (
                    f"https://raydium.io/clmm/create-position/?pool_id={row.get('id')}"
                    if pool_type == "Concentrated"
                    else f"https://raydium.io/liquidity/increase/?mode=add&pool_id={row.get('id')}"
                ),
            },
        }
        item["radar_command"] = (
            f"Start Pool Radar -{item['pair']} -{item['risk_tier']} "
            f"-dex {dex_modifier} -top 3"
        )
        items.append(item)

    items.sort(key=lambda item: item["tvl_usd"], reverse=True)
    meta = {
        "pools_scanned": len(rows),
        "pools_after_filter": len(filtered),
        "pools_dropped": dropped,
        "duplicates_removed": max(0, len(rows) - len(filtered) - dropped),
        "tvl_floor_usd": TVL_FLOOR_USD,
    }
    return items, meta


def _state_path(out_root: Path) -> Path:
    return out_root / "state" / "search-pair-state.json"


def _load_state(path: Path) -> dict[str, Any]:
    empty = {"schema_version": STATE_SCHEMA, "generation": 0, "pairs": {}}
    if not path.exists():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    pairs = data.get("pairs")
    if not isinstance(pairs, dict):
        pairs = {}
    try:
        generation = int(data.get("generation") or 0)
    except (TypeError, ValueError):
        generation = 0
    return {
        "schema_version": STATE_SCHEMA,
        "generation": max(generation, 0),
        "pairs": pairs,
    }


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def _state_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + 30
    while True:
        try:
            handle = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 120:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise PoolRadarError(
                    "Не удалось захватить блокировку истории поиска"
                ) from None
            time.sleep(0.1)
    try:
        os.write(handle, str(os.getpid()).encode("ascii"))
        yield
    finally:
        os.close(handle)
        lock_path.unlink(missing_ok=True)


def _pair_eligible(pair: str, state: dict[str, Any], generation: int) -> bool:
    record = (state.get("pairs") or {}).get(pair)
    if not isinstance(record, dict):
        return True
    try:
        last_generation = int(record.get("last_generation") or 0)
        cooldown = int(record.get("cooldown") or COOLDOWN_MIN)
    except (TypeError, ValueError):
        return True
    return generation - last_generation >= max(cooldown, COOLDOWN_MIN)


def _choose_category(
    items: list[dict[str, Any]],
    *,
    tier: str,
    top: int,
    used_pairs: set[str],
    state: dict[str, Any],
    generation: int,
    rng: random.Random,
    allow_no_risk: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    candidates = [
        item for item in items
        if item["risk_tier"] == tier and item["pair"] not in used_pairs
    ]
    eligible = [
        item for item in candidates
        if _pair_eligible(item["pair"], state, generation)
    ]
    tier_mix = False
    if tier == "low_risk" and allow_no_risk and len(eligible) < top:
        extra = [
            item for item in items
            if item["risk_tier"] == "no_risk" and item["pair"] not in used_pairs
        ]
        candidates.extend(extra)
        tier_mix = bool(extra)

    eligible = [
        item for item in candidates
        if _pair_eligible(item["pair"], state, generation)
    ]
    recent = [
        item for item in candidates
        if not _pair_eligible(item["pair"], state, generation)
    ]
    ordered = sorted(eligible, key=lambda item: (item["pair"], -item["tvl_usd"], item["pool_id"]))
    rng.shuffle(ordered)
    chosen: list[dict[str, Any]] = []
    chosen_pairs: set[str] = set()
    for item in ordered:
        if item["pair"] in chosen_pairs:
            continue
        chosen.append(item)
        chosen_pairs.add(item["pair"])
        if len(chosen) >= top:
            break

    relaxed = False
    if len(chosen) < top and recent:
        relaxed = True

        def last_generation(item: dict[str, Any]) -> int:
            record = (state.get("pairs") or {}).get(item["pair"]) or {}
            try:
                return int(record.get("last_generation") or 0)
            except (TypeError, ValueError):
                return 0

        rng.shuffle(recent)
        recent.sort(key=last_generation)
        for item in recent:
            if item["pair"] in chosen_pairs:
                continue
            chosen.append(item)
            chosen_pairs.add(item["pair"])
            if len(chosen) >= top:
                break

    return chosen, {
        "available": len(candidates),
        "eligible": len(eligible),
        "relaxed": relaxed,
        "tier_mix": tier_mix,
    }


def _format_usd(value: Any) -> str:
    if value is None:
        return "н/д"
    number = _float(value)
    if number >= 1_000_000_000:
        return f"${number / 1_000_000_000:.2f}B"
    if number >= 1_000_000:
        return f"${number / 1_000_000:.2f}M"
    if number >= 1_000:
        return f"${number / 1_000:.1f}K"
    return f"${number:.0f}"


def _format_apr(value: Any) -> str:
    return "н/д" if value is None else f"{_float(value):.2f}%"


def build_telegram_text(categories: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for category in categories:
        emoji = RISK_EMOJI.get(category["tier"], "")
        label = RISK_LABELS.get(category["tier"], category["tier"])
        for item in category["items"]:
            lines.append(
                f"{emoji} {label}: {item['pair']}; TVL {_format_usd(item['tvl_usd'])}; "
                f"APR {_format_apr(item['apr_24h_pct'])}; "
                f"{item['links']['geckoterminal_pool']}"
            )
    lines.append("Источник: Raydium API v3")
    return "\n".join(lines)


_PAIR_LINE_RE = re.compile(
    r"^(?P<prefix>.+?:\s)(?P<pair>[^;—]+)[;—]\s*TVL (?P<tvl>[^;—]+)[;—]\s*"
    r"APR (?P<apr>[^;—]+)[;—]\s*(?P<link>https?://\S+)$"
)


def build_telegram_html(text: str) -> str:
    """Turn the plain pair text into Telegram HTML with bold values.

    The textarea keeps readable plain text; bold is applied only to the
    outgoing message. Lines that don't match the pair format are escaped
    as-is, so manual edits cannot break Telegram's HTML parser.
    """
    lines: list[str] = []
    for line in text.splitlines():
        match = _PAIR_LINE_RE.match(line)
        if match:
            prefix = html_escape(match.group("prefix"))
            pair = html_escape(match.group("pair").strip())
            tvl = html_escape(match.group("tvl").strip())
            apr = html_escape(match.group("apr").strip())
            link = html_escape(match.group("link").strip())
            lines.append(
                f"{prefix}<b>{pair}</b>; <b>TVL {tvl}</b>; "
                f"<b>APR {apr}</b>; {link}"
            )
        else:
            lines.append(html_escape(line))
    return "\n".join(lines)


def _markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Raydium CLMM — пары ликвидности",
        "",
        "**Команда:** `search pair`  ",
        f"**Снимок данных:** {payload['generated_at']}  ",
        f"**Поколение:** {payload['generation']}  ",
        f"**Seed:** `{payload['seed']}`  ",
        f"**Модификатор:** `-dex {payload['modifiers']['dex']}`  ",
        f"**Выборка:** {payload['universe']['pools_scanned']} пулов просканировано, "
        f"{payload['universe']['pools_after_filter']} после фильтра TVL ≥ $100K "
        f"({payload['universe']['pages']} стр.).",
        "",
    ]
    for category in payload["risk_categories"]:
        lines.extend(
            [
                f"## {category['label']} (`{category['tier']}`)",
                "",
                "| # | Пара | DEX/тип | Комиссия | TVL | APR 24ч | Риск | Ссылка |",
                "|---:|---|---|---:|---:|---:|---|---|",
            ]
        )
        for item in category["items"]:
            lines.append(
                f"| {item['rank_in_category']} | {item['pair']} | {item['dex']} | "
                f"{item['fee_tier_pct']:.2f}% | {_format_usd(item['tvl_usd'])} | "
                f"{_format_apr(item['apr_24h_pct'])} | `{item['risk_tier']}` "
                f"({item['risk_score']}) | [GeckoTerminal]({item['links']['geckoterminal_pool']}) |"
            )
        lines.append("")
        for item in category["items"]:
            lines.append(
                f"- **{item['pair']}**: {item['why_tier']} "
                f"Флаги: {', '.join(item['risk_flags']) or '—'}."
            )
        lines.append("")
    lines.extend(
        [
            "## Текст для Telegram",
            "",
            "```text",
            payload["telegram_text"],
            "```",
            "",
            "## Источник",
            "",
            "- Raydium API v3",
            "",
            "## Предупреждения",
            "",
            "- APR — не APY; доходность не гарантирована и может упасть.",
            "- CLMM: возможен выход цены из диапазона и потеря стоимости из-за IL.",
            "- Пара может быть помечена `unverified_token`: токен вне белого списка.",
            f"- Повтор пары возможен только после {COOLDOWN_MIN}–{COOLDOWN_MAX} "
            "новых генераций; при нехватке свежих кандидатов это правило может "
            "быть ослаблено с предупреждением.",
        ]
    )
    for warning in payload["meta"]["warnings"]:
        lines.append(f"- {warning}")
    lines.extend(["", "**Не является инвестиционной рекомендацией.**", ""])
    return "\n".join(lines)


def _new_out_dir(out_root: Path, now_local: datetime) -> Path:
    base = out_root / f"{now_local:%Y-%m-%d-%H%M%S}-search-pair"
    candidate = base
    index = 2
    while candidate.exists():
        candidate = out_root / f"{base.name}-{index}"
        index += 1
    candidate.mkdir(parents=True)
    return candidate


def search_pairs(
    *,
    out_root: Path | None = None,
    top: int = 3,
    mode: str = "all",
    dex: str = "raydium-clmm",
    seed: str | None = None,
    pages: int | None = None,
) -> SearchPairResult:
    if dex not in DEX_POOL_TYPES:
        raise PoolRadarError(f"Неизвестный DEX: {dex}")
    if mode not in {"all", *RISK_TIERS}:
        raise PoolRadarError(f"Неизвестный режим: {mode}")
    if not 1 <= top <= 10:
        raise PoolRadarError("top должен быть от 1 до 10")
    if pages is not None and not 1 <= pages <= MAX_PAGES:
        raise PoolRadarError(f"pages должен быть от 1 до {MAX_PAGES}")
    requested_pages = pages or INITIAL_PAGES
    rows, fetch_meta = fetch_pool_rows(
        dex=dex, pages=requested_pages, page_size=PAGE_SIZE
    )
    items, universe = build_items(rows)
    selected_tiers = RISK_TIERS if mode == "all" else (mode,)

    def enough_candidates() -> bool:
        for tier in selected_tiers:
            pairs = {item["pair"] for item in items if item["risk_tier"] == tier}
            if len(pairs) < top:
                return False
        return True

    if pages is None and requested_pages < MAX_PAGES and not enough_candidates():
        rows, fetch_meta = fetch_pool_rows(dex=dex, pages=MAX_PAGES, page_size=PAGE_SIZE)
        items, universe = build_items(rows)

    out_root = out_root or get_settings().pool_radar_path
    out_root.mkdir(parents=True, exist_ok=True)
    state_path = _state_path(out_root)
    now_local = datetime.now().astimezone()
    now_utc = datetime.now(timezone.utc)
    warnings: list[str] = []

    with _state_lock(state_path):
        state = _load_state(state_path)
        generation = int(state.get("generation") or 0) + 1
        seed_text = seed or (
            f"{now_local:%Y-%m-%d}:{generation}:{dex}:{top}:{mode}"
        )
        rng = random.Random(seed_text)
        used_pairs: set[str] = set()
        categories: list[dict[str, Any]] = []
        selected_items: list[dict[str, Any]] = []

        for tier in selected_tiers:
            chosen, info = _choose_category(
                items,
                tier=tier,
                top=top,
                used_pairs=used_pairs,
                state=state,
                generation=generation,
                rng=rng,
                allow_no_risk=tier == "low_risk",
            )
            if len(chosen) < top:
                warnings.append(
                    f"{tier}: найдено только {len(chosen)} пар из {top} — "
                    "расширьте выборку или подождите следующую генерацию."
                )
            if info["relaxed"]:
                warnings.append(
                    f"{tier}: кулдаун {COOLDOWN_MIN}–{COOLDOWN_MAX} генераций "
                    "ослаблен из-за нехватки свежих пар."
                )
            if info["tier_mix"]:
                warnings.append(
                    f"{tier}: в категорию низкого риска добавлены пулы no_risk."
                )
            category_items = []
            for index, selected in enumerate(chosen, 1):
                item = dict(selected)
                item["category"] = tier
                item["rank_in_category"] = index
                category_items.append(item)
                selected_items.append(item)
                used_pairs.add(item["pair"])
            categories.append(
                {
                    "tier": tier,
                    "label": RISK_LABELS[tier],
                    "emoji": RISK_EMOJI[tier],
                    "items": category_items,
                }
            )

        if not selected_items:
            raise PoolRadarError(
                "Не найдено ни одной пары: Raydium API вернул пустую выборку."
            )

        state["generation"] = generation
        state["updated_at"] = _iso(now_utc)
        pairs_state = state.setdefault("pairs", {})
        for item in selected_items:
            pairs_state[item["pair"]] = {
                "last_generation": generation,
                "cooldown": rng.randint(COOLDOWN_MIN, COOLDOWN_MAX),
                "last_seen_at": _iso(now_utc),
                "pool_id": item["pool_id"],
                "risk_tier": item["risk_tier"],
            }
        cutoff = generation - 100
        for pair, record in list(pairs_state.items()):
            if not isinstance(record, dict):
                pairs_state.pop(pair, None)
                continue
            try:
                if int(record.get("last_generation") or 0) < cutoff:
                    pairs_state.pop(pair, None)
            except (TypeError, ValueError):
                pairs_state.pop(pair, None)
        _save_state(state_path, state)

    source_url = fetch_meta["urls"][0] if fetch_meta.get("urls") else (
        f"{RAYDIUM_API}/pools/info/list?poolType=concentrated"
    )
    telegram_text = build_telegram_text(categories)
    payload = {
        "schema_version": OUTPUT_SCHEMA,
        "generated_at": _iso(now_utc),
        "command": "search pair",
        "mode": "search_pair",
        "modifiers": {
            "dex": dex,
            "top": top,
            "mode": mode,
        },
        "generation": generation,
        "seed": seed_text,
        "cooldown_generations": {"min": COOLDOWN_MIN, "max": COOLDOWN_MAX},
        "universe": {
            **universe,
            "source": fetch_meta["source"],
            "pool_type": fetch_meta["pool_type"],
            "pages": fetch_meta["pages"],
            "page_size": fetch_meta["page_size"],
            "pools_scanned": fetch_meta["pools_scanned"],
            "snapshot_at": _iso(now_utc),
            "source_url": source_url,
        },
        "risk_categories": categories,
        "items": selected_items,
        "telegram_text": telegram_text,
        "source": {
            "name": "Raydium API v3",
            "url": source_url,
        },
        "chart": None,
        "meta": {
            "warnings": warnings,
            "not_financial_advice": True,
        },
    }
    out_dir = _new_out_dir(out_root, now_local)
    json_path = out_dir / "pool-radar.json"
    md_path = out_dir / "pool-radar.md"
    text_path = out_dir / "liquidity-pairs.txt"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md_path.write_text(_markdown(payload), encoding="utf-8")
    text_path.write_text(telegram_text + "\n", encoding="utf-8")
    return SearchPairResult(
        out_dir=out_dir,
        json_path=json_path,
        md_path=md_path,
        text_path=text_path,
        payload=payload,
    )


def state_digest(path: Path) -> str:
    """Короткий отпечаток истории — для диагностики, без раскрытия данных."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.exists() else "missing"
