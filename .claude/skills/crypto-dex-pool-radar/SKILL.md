---
name: crypto-dex-pool-radar
description: По команде «Start Pool Radar» собирает пулы Raydium с TVL, APR и объёмами, делит их по уровням относительного риска (-no_risk, -low_risk, -med_risk, -high_risk), показывает список пар (-list) и строит график выбранной пары (-SOL/USDC) по GeckoTerminal с точной ссылкой на пул. Не даёт инвестиционных рекомендаций.
---

# Crypto DEX Pool Radar

Скилл для Агента CP: собирает актуальные данные о пулах ликвидности Raydium, считает относительный риск, показывает TVL/APR/объёмы и готовит график конкретной пары.

Скилл **не является** инвестиционной рекомендацией. Он **не гарантирует** доходность, **не называет** пулы безопасными и **не заменяет** проверку смарт-контракта, токена и эмитента. Слово `no_risk` в команде — это название уровня «минимальный относительный риск», а не обещание отсутствия риска.

---

## Когда использовать

Пользователь пишет команду, которая начинается с:

```text
Start Pool Radar
```

Поддерживаемые режимы:

| Команда | Что делает |
|---|---|
| `Start Pool Radar` | Обзор: контекст Raydium, распределение пулов по риску, топ по TVL и APR |
| `Start Pool Radar -no_risk` | Пулы с минимальным относительным риском |
| `Start Pool Radar -low_risk` | Пулы с низким относительным риском |
| `Start Pool Radar -med_risk` | Пулы со средним относительным риском |
| `Start Pool Radar -high_risk` | Пулы с высоким относительным риском |
| `Start Pool Radar -list` | Нумерованный список пар для выбора графика |
| `Start Pool Radar -SOL/USDC` | График и карточка конкретной пары |

Если команда не начинается с `Start Pool Radar`, этот скилл **не применяется**. Для новостей используется существующий скилл `crypto-ai-news-to-social` и команда `Start Search News`.

---

## Синтаксис команд

```text
Start Pool Radar [режим] [модификаторы]
```

### Режимы

- `-no_risk` — минимальный относительный риск.
- `-low_risk` — низкий относительный риск.
- `-med_risk` — средний относительный риск.
- `-high_risk` — высокий относительный риск.
- `-list` — список пар для графика.
- `-<TOKEN/TOKEN>` — график пары, например `-SOL/USDC`, `-RAY/USDC`, `-JitoSOL/SOL`.
- `-<TOKEN/TOKEN>@<pool_id>` — график конкретного пула, если у пары несколько пулов.

### Модификаторы

| Модификатор | Значение | По умолчанию |
|---|---|---|
| `-top N` | Сколько строк показать | `10`, максимум `50` |
| `-tf 1h\|4h\|1d` | Таймфрейм графика | `1h` |
| `-days N` | Глубина графика | `7` для `1h`, `30` для `4h`, `90` для `1d` |
| `-dex raydium\|raydium-clmm\|all` | Фильтр типа пула | `all` |
| `-json` | Показать только путь к JSON и краткий статус | выключено |
| `-post` | Подготовить черновик поста для Telegram | выключено |

Соответствие `-dex` и Raydium API:

- `-dex raydium` → `poolType=standard` (AMM v4 и CPMM);
- `-dex raydium-clmm` → `poolType=concentrated`;
- `-dex all` → `poolType=all`.

### Примеры

```text
Start Pool Radar
Start Pool Radar -no_risk
Start Pool Radar -low_risk -top 15
Start Pool Radar -high_risk -top 20
Start Pool Radar -list
Start Pool Radar -list -med_risk
Start Pool Radar -SOL/USDC
Start Pool Radar -SOL/USDC -tf 4h -days 30
Start Pool Radar -SOL/USDC@3ucNos4NbumPLZNWztqGHNFFgkHeRMBQAVemeeomsUxv
```

### Правила разбора

- Команда и флаги регистронезависимы: `-SOL/USDC` = `-sol/usdc`.
- Пары с `WSOL` и `SOL` считаются одной парой; в отчёте показывай `SOL`, но сохраняй mint-адрес WSOL.
- Символы с ведущим `$` нормализуй для поиска (`$WIF` → `WIF`), но в отчёте можно оставить исходное написание.
- Если флаг неизвестен — **не угадывай**. Спроси пользователя, что он имел в виду, и покажи список допустимых флагов.
- Если указаны два режима одновременно (`-no_risk -high_risk`) — спроси, какой оставить.
- Если `-top` больше 50 — ограничь 50 и предупреди.
- Если `-days` больше допустимого для таймфрейма — ограничь и предупреди.

---

## Что выдать

### Режим обзора

1. Контекст протокола Raydium: TVL Raydium API, TVL и 30d-тренд DefiLlama (отдельно, с источниками), объём 24ч/7д/30д.
2. Сколько пулов попало в выборку и сколько отброшено.
3. Распределение по уровням риска: `no_risk` / `low_risk` / `med_risk` / `high_risk`.
4. Топ-10 по TVL с уровнем риска.
5. Топ-5 по APR среди пулов с TVL ≥ $1M (чтобы не показывать мусорные выбросы).
6. Подсказку: `Start Pool Radar -list` для выбора пары и `Start Pool Radar -no_risk` для минимального риска.

### Режим уровня риска

Таблица пулов выбранного уровня, отсортированная:

- `no_risk`, `low_risk` — сначала меньший риск, затем больший TVL;
- `med_risk` — сначала больший TVL, затем меньший риск;
- `high_risk` — сначала больший риск, затем больший TVL.

Если пулов в уровне меньше `-top`, показать все и сказать: «В выборке больше нет пулов этого уровня». Если пулов нет — сказать об этом и предложить соседний уровень. **Не понижать порог молча.**

### Режим `-list`

Нумерованный список пар, из которого пользователь выбирает график. Каждая строка:

```text
1. SOL/USDC — Raydium CLMM 0.04% — TVL $5.6M — APR 33.8% — low_risk — 3ucNos…omsUxv — <ссылка>
```

В конце:

```text
Выберите пару и отправьте: Start Pool Radar -SOL/USDC
Если у пары несколько пулов, по умолчанию будет выбран пул с наибольшим TVL.
Точный пул: Start Pool Radar -SOL/USDC@<pool_id>
```

### Режим графика

1. Карточка пары: DEX, тип пула, комиссия, TVL, APR 24ч/7д/30д, объём 24ч.
2. OHLCV-сводка: open/high/low/close, изменение за период, суммарный объём, число свечей.
3. Sparkline в тексте (если есть данные).
4. Файл графика: `chart-<PAIR>.svg` и/или `chart-<PAIR>.png`.
5. **Точная ссылка на источник пары** — страница пула на GeckoTerminal, не homepage.
6. Риск-блок: уровень, score, 1–3 флага, почему такой уровень.
7. Предупреждение: APR не гарантирован, возможна потеря стоимости из-за IL/депега/выхода цены из диапазона.

---

## Источники данных

| Приоритет | Источник | Ключ | Что берём |
|---:|---|---|---|
| 1 | Raydium API v3 | Не нужен | Пулы, TVL, APR, объёмы, типы, mint-адреса |
| 2 | DefiLlama free API | Не нужен | TVL протокола, 30d-тренд, объёмы DEX |
| 3 | GeckoTerminal Public API | Не нужен | Карточка пула, OHLCV, точная ссылка на пару |
| 4 | Birdeye Data API | **Нужен** | Резервные OHLCV, если ключ уже настроен |
| 5 | Firecrawl | Не нужен (keyless) | Доставка JSON/страниц и скриншотов |

### Raydium API v3

База: `https://api-v3.raydium.io`

Проверенные эндпоинты:

```http
GET /main/info
GET /pools/info/list?poolType=all&poolSortField=liquidity&sortType=desc&pageSize=25&page=1
GET /pools/info/ids?ids=<pool_id>
```

Ответ обёрнут:

```json
{"id": "<request_id>", "success": true, "data": {}}
```

Если `success: false`, читай `msg` и не повторяй запрос вслепую.

Ограничения:

- `poolType`: только `all`, `standard`, `concentrated`. Значения `stable` и `launchlab` возвращают ошибку.
- `poolSortField`: `liquidity`, `volume24h`, `fee24h`, `apr24h`, `apr7d`, `apr30d`.
- Для вселенной используй **только `liquidity`**. Сортировка `apr24h` содержит выбросы с `tvl = 0` и абсурдными APR.
- `pageSize` технически до 500, но для контекста бери 25–50. Не тяни 500 пулов одним куском.
- Эндпоинт `/pools/info/list-v2` существует, но `poolType=all` может вернуть `query poolType check error`. Используй `/pools/info/list`.

### DefiLlama: где нужен ключ, а где нет

**Бесплатно и без ключа:**

- `https://api.llama.fi` — TVL протоколов, история.
- `https://coins.llama.fi` — цены монет.
- `https://stablecoins.llama.fi` — стейблкоины.
- `https://yields.llama.fi` — старые yields-эндпоинты (но см. ниже).

Бесплатные хосты **не читают API-ключ**. Даже если ключ есть, запрос на `api.llama.fi` идёт по бесплатному тарифу с лимитами.

**Важно: старые yields-эндпоинты объявлены deprecated:**

- `/yields/pools` → платный `/yields/v1/pools` (тот же формат) или новый `/yields/v2/earn`.
- `/yields/chart/{pool}` → `/yields/v1/chart/{pool}` или `/yields/v2/earn/{id}/history`.

`/yields/pools` отдаёт ~11 МБ и **игнорирует** `?project=raydium-amm` — фильтровать приходится локально. В этом скилле он **не используется**. Для APR пулов Raydium достаточно Raydium API v3.

**Платный API:**

- База: `https://pro-api.llama.fi/{API_KEY}/...`
- Ключ передаётся **в пути**, не в заголовке и не в query-параметре.
- Тариф API: **$300/мес или $3 000/год**, 1 000 запросов/мин, 1 млн вызовов/мес, $0.60 за дополнительные 1 000 вызовов.
- DefiLlama Pro за **$40.83/мес** (списывается $490/год) — это дашборды, CSV и LlamaAI, **не API-ключ**.
- MCP-сервер DefiLlama требует платный API-план.

**Что использовать в этом скилле:**

```http
GET https://api.llama.fi/protocol/raydium
GET https://api.llama.fi/tvl/raydium
GET https://api.llama.fi/summary/dexs/raydium?dataType=dailyVolume&excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true
```

Последний эндпоинт отдаёт ~3.5 КБ и содержит `total24h`, `total7d`, `total30d`, `change_1d`. Это безопасно для контекста.

`/protocol/raydium` отдаёт ~330 КБ истории. Не вставляй его целиком в контекст: либо обработай кодом и оставь только последнюю точку и точку 30 дней назад, либо возьми только `/tvl/raydium` и честно напиши, что 30d-динамика недоступна.

### TVL: две методики, не смешивай

- `https://api-v3.raydium.io/main/info` — TVL в трактовке Raydium (на срезе 27.11.2026 ≈ $1.59B).
- `https://api.llama.fi/protocol/raydium` — TVL в методике DefiLlama (на том же срезе ≈ $809.4M, −29.4% за 30 дней).

Это разные числа, потому что разные методики учёта. Не применяй процент изменения DefiLlama к TVL Raydium и не выдавай одно за другое. В отчёте указывай источник рядом с каждым числом:

```text
TVL Raydium: $1.59B (Raydium API)
TVL DefiLlama: $809.4M, −29.4% за 30д (DefiLlama)
```

Если нужен один «тренд», бери 30d-изменение из DefiLlama и подписывай его как тренд DefiLlama. Если нужен TVL протокола — бери Raydium API и не подписывай его как DefiLlama.

### GeckoTerminal Public API

База: `https://api.geckoterminal.com/api/v2`

```http
GET /networks/solana/pools/{pool_address}
GET /networks/solana/pools/{pool_address}/ohlcv/hour?aggregate=1&limit=168&currency=usd
GET /networks/solana/pools/{pool_address}/ohlcv/day?aggregate=1&limit=30&currency=usd
GET /search/pools?query=SOL%20USDC&network=solana&page=1
```

Поля пула:

- `attributes.name` — например `SOL / USDC 0.01%`;
- `attributes.address` — адрес пула;
- `attributes.reserve_in_usd` — ликвидность/TVL;
- `attributes.volume_usd.h24`;
- `attributes.price_change_percentage`;
- `attributes.base_token_price_usd`, `quote_token_price_usd`;
- `relationships.dex.data.id` — `raydium` или `raydium-clmm`.

OHLCV:

```json
{"data": {"attributes": {"ohlcv_list": [["<ts>", "<open>", "<high>", "<low>", "<close>", "<volume>"]]}}}
```

Свечи приходят **от новых к старым**. Перед расчётами отсортируй по timestamp по возрастанию. `limit` до 1000. `currency=usd`.

Лимит публичного API — около **10 запросов в минуту** (консервативно). Кеш данных — около 1 минуты. Не делай больше 10 запросов подряд.

GeckoTerminal **не отдаёт APY/APR**. APR берётся из Raydium API.

Точная ссылка на пару:

```text
https://www.geckoterminal.com/solana/pools/{pool_address}
```

Это единственная правильная ссылка «на источник именно этой пары». Не заменяй её ссылкой на homepage GeckoTerminal.

### Birdeye (опционально)

Birdeye требует ключ:

```http
X-API-KEY: <ключ>
x-chain: solana
```

База: `https://public-api.birdeye.so`

```http
GET /defi/ohlcv?address={token}&type=15m&currency=usd&chart_type=price&time_from=<ts_from>&time_to=<ts_to>&ui_amount_mode=raw
GET /defi/ohlcv/pair
```

Бесплатный тариф Standard: **30 000 CU/мес, 1 запрос/сек**, ограниченный набор эндпоинтов. OHLCV входит.

Используй Birdeye только как резерв, если ключ уже есть в окружении. Страницы `birdeye.so/token/...` и `birdeyeterminal.com/...` нестабильны (404/403 при проверке), поэтому **не делай Birdeye основной ссылкой на пару**. Основная ссылка — GeckoTerminal pool page.

### Firecrawl

Если у CP есть только Firecrawl, а не shell:

- `firecrawl_scrape` умеет открывать JSON-API и возвращает JSON в fenced-блоке ```` ```json ... ``` ````. Разбери его.
- Для API используй `formats: ["markdown"]`, `onlyMainContent: false`, `maxAge: 0`.
- Для скриншота графика: `formats: ["screenshot"]`, `screenshotOptions: {"viewport": {"width": 1440, "height": 900}}`, `onlyMainContent: false`, `waitFor: 5000`, `maxAge: 0`.
- Не скрейпь 11-мегабайтный `/yields/pools`. Это лишние кредиты и риск обрезать ответ.
- Если Firecrawl вернул 402/429 — остановись и сообщи пользователю, не повторяй запросы.

---

## Как забирать данные

### Предпочтительный порядок

1. Если доступен shell (`curl`, `python`) — используй его: быстрее и не тратит кредиты Firecrawl.
2. Если shell нет — используй Firecrawl `firecrawl_scrape` по URL API.
3. Если оба недоступны — скажи, что источник недоступен, не выдумывай данные.

### Вселенная пулов

1. Запроси `/pools/info/list` с `poolType=all`, `poolSortField=liquidity`, `sortType=desc`, `pageSize=25`, `page=1`.
2. Повтори для страниц 2–4 (итого до 100 пулов). Если нужно больше — до 8 страниц (200 пулов), но не больше.
3. После каждой страницы сразу сворачивай данные в компактные строки:

```text
pool_id | symbolA/symbolB | type | programId | pooltype | tvl | apr24 | apr7 | apr30 |
feeApr24 | rewardApr24 | volume24 | volume7 | volume30 | feeRate | mintA | mintB | tagsA | tagsB
```

4. Сырой JSON страницы не держи в контексте после нормализации.
5. Отбрось `tvl <= 0` и `tvl < 100000`.
6. Дедуплицируй по `pool_id`.

Если пулов в уровне риска меньше `-top`, расширь выборку до 200 пулов (8 страниц), но не меняй пороги риска.

### Нормализация полей

| Поле отчёта | Откуда | Формула/примечание |
|---|---|---|
| `pool_id` | `id` | — |
| `pair` | `mintA.symbol` / `mintB.symbol` | Порядок — по quote-приоритету |
| `dex` | `type`, `pooltype` | `Raydium CLMM`, `Raydium CPMM`, `Raydium AMM v4` |
| `pool_type` | `type`, `pooltype` | `Concentrated` → CLMM; `Standard` + `Cpmm` → CPMM; `Amm`/`675kPX...` → AMM v4 |
| `fee_tier_pct` | `feeRate * 100` | `0.0001` → `0.01%` |
| `tvl_usd` | `tvl` | — |
| `apr_24h_pct` | `day.apr` | Уже в процентах |
| `apr_7d_pct` | `week.apr` | Если `0` и `day.apr > 0` — писать `н/д`, не `0%` |
| `apr_30d_pct` | `month.apr` | Если `0` и `day.apr > 0` — писать `н/д`, не `0%` |
| `fee_apr_24h_pct` | `day.feeApr` | — |
| `reward_apr_24h_pct` | сумма `day.rewardApr[].apr` | Может быть `0` |
| `volume_24h_usd` | `day.volume` | — |
| `volume_7d_usd` | `week.volume` | — |
| `volume_30d_usd` | `month.volume` | — |
| `turnover_24h` | `day.volume / tvl` | Если `tvl > 0` |
| `mint_a`, `mint_b` | `mintA.address`, `mintB.address` | — |
| `tags_a`, `tags_b` | `mintA.tags`, `mintB.tags` | `hasFreeze` и другие теги |
| `token_program_a/b` | `mintA.programId`, `mintB.programId` | Token-2022 = `TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb` |
| `raydium_tags` | `pooltype` (массив) | `Clmm`, `Cpmm`, `Amm`, `RWA`, `Stables`, `LSTs` |

**Не используй `price` как цену в USD.** В Raydium API поле `price` — это цена mintA в mintB, а не обязательно в долларах. Для USD-цены бери GeckoTerminal `base_token_price_usd` / `quote_token_price_usd`.

### Порядок токенов в паре

Quote-приоритет (токен справа):

```text
USDC, USDT, USD1, USDS, DAI, PYUSD, FDUSD, USDY, USX, USDv, EURC, SOL, WSOL
```

Если один токен из списка — он справа. Если оба — сначала менее приоритетный, справа — более приоритетный. Если ни один — сохраняй порядок mintA/mintB. `WSOL` показывай как `SOL`, но mint сохраняй.

### Кеш и свежесть

Кеш: `~/content/pool-radar/cache/`.

| Данные | TTL |
|---|---:|
| Список пулов Raydium | 5 минут |
| Карточка пула GeckoTerminal | 1 минута |
| OHLCV GeckoTerminal | 1 минута |
| TVL/объёмы DefiLlama | 10 минут |

В отчёте указывай `snapshot_at` и `cache_age_sec`. Если данные старше 15 минут — флаг `stale_data`.

---

## Классификация токенов и пулов

### Сначала — официальные теги Raydium

В массиве `pooltype` Raydium сам помечает пулы (например, `["Clmm"]` или `["Amm","OpenBookMarket"]`):

- `Stables` — стейбл-пул;
- `LSTs` — пул ликвидного стейкинга;
- `RWA` — пул токенизированного актива;
- `Clmm` — концентрированная ликвидность;
- `Cpmm` — CPMM;
- `Amm` — старый AMM v4;
- `OpenBookMarket` — старый рынок AMM v4.

Проверяй теги через `in` (`"Stables" in pooltype`), не сравнивай `pooltype` строкой: API возвращает массив.

**Используй эти теги раньше символьных эвристик.** Это снижает число ошибок: например, `USDv` может не быть в твоём списке стейблов, но Raydium помечает пул как `Stables`.

### Символьная классификация (fallback)

| Класс | Примеры | Примечание |
|---|---|---|
| `stable` | USDC, USDT, USD1, USDS, DAI, PYUSD, FDUSD, USDe, sUSDe, USDY, USX, USDv, EURC | Если символ начинается/заканчивается на `USD` — тоже stable-like |
| `blue` | SOL, WSOL, RAY, JUP, PYTH | Консервативный белый список |
| `lst` | JitoSOL, mSOL, hSOL, bSOL, jupSOL, INF, laineSOL, vSOL, stSOL | Ликвидный стейкинг |
| `rwa` | NVDAx, TSLAx, SPYx, QQQx, GOOGLx, CRCLx, SPCXx, XYL, XPTY | Токенизированные акции/фонды; проверяй эмитента |
| `long` | все остальные | Длинный хвост; **не приговор токену**, а сигнал проверить |

Правила:

- Если `Stables` в `pooltype` → пара считается `stable/stable`, даже если символы не в списке.
- Если `LSTs` в `pooltype` → пара `LST/LST` или `SOL/LST`.
- Если `RWA` в `pooltype` → пара RWA; не относись к ней как к обычному long-tail.
- Если токен не попал ни в один класс → `long` + флаг `unverified_token`.
- `hasFreeze` у USDC/USDT — нормальная особенность эмитента, **не штрафуй** за это стейбл-леги. Штрафуй только long/RWA-леги.
- Token-2022 у известного стейбла/блючипа — информационный флаг, не штраф. У long/RWA — штраф.

---

## Риск-модель

Модель двухмерная:

```text
risk_score = asset_risk (0–60) + pool_risk (0–40), максимум 100
```

Чем выше score, тем выше относительный риск.

### 1. Asset risk (0–60)

Сначала определи класс пары по тегам Raydium, затем по символам.

| Класс пары | Asset risk |
|---|---:|
| `stable / stable` | 0 |
| `stable / blue` | 15 |
| `stable / LST` | 18 |
| `blue / blue` | 20 |
| `blue / LST` | 20 |
| `LST / LST` | 25 |
| `stable / RWA` | 35 |
| `blue / RWA` | 40 |
| `stable / long` | 45 |
| `blue / long` | 50 |
| `LST / long` | 50 |
| `RWA / long` | 55 |
| `long / long` | 60 |

Если комбинации нет в таблице (например, `LST / RWA`), бери более рискованный класс из двух; если сомневаешься — считай по строке с `long`. Консервативно — не ошибёшься.

Поправки (суммарно, но asset risk не выше 60):

- yield-bearing стейбл (`USDY`, `USDe`, `sUSDe`) → `+3`;
- `hasFreeze` у long/RWA-лега → `+5`, флаг `freeze_authority`;
- Token-2022 у long/RWA-лега → `+5`, флаг `token_2022`;
- `RWA`-пул → флаг `rwa_pool` (без дополнительных баллов, риск уже в матрице).

### 2. Pool risk (0–40)

| Компонент | Условие | Баллы |
|---|---|---:|
| TVL | ≥ $50M | 0 |
| | $20–50M | 1 |
| | $10–20M | 2 |
| | $3–10M | 5 |
| | $1–3M | 9 |
| | $250K–1M | 14 |
| | $100–250K | 18 |
| Тип пула | Standard / CPMM | 0 |
| | Concentrated / CLMM | 8 |
| | AMM v4 (`675kPX...` или `Amm`) | 15 (вместо 0/8) |
| APR 24ч | ≤ 10% | 0 |
| | 10–25% | 2 |
| | 25–50% | 5 |
| | 50–100% | 8 |
| | 100–500% | 12 |
| | > 500% | 15 + `apr_outlier` |
| Доля rewards | > 50% APR | +3 |
| | > 80% APR | +5 (вместо +3) |
| Оборот 24ч / TVL | < 0.005 | +6 + `low_turnover` |
| | 0.005–0.02 | +3 |
| | 0.02–1.0 | 0 |
| | 1.0–3.0 | +2 |
| | > 3.0 | +4 + `hot_turnover` |
| APR-спайк | `apr24 > 2 × apr30` и `apr24 > 20` и `apr30 > 0` | +4 |

`pool_risk` не выше 40.

Глобальный тренд TVL протокола (DefiLlama 30d) **не входит в score**: он одинаково влияет на все пулы и не помогает их сравнивать. Выводи его отдельной строкой контекста и глобальным флагом `protocol_tvl_drawdown` в `meta.warnings`.

### 3. Жёсткие правила

- `tvl < $100K` → не включать в топ-списки. Если пользователь явно просит такую пару — показать с флагом `tvl_below_floor` и уровнем `high_risk`.
- `apr24 > 1000%` или `apr_outlier` → принудительно `high_risk`.
- `unverified_token` → флаг; уровень считается по матрице, но long-пара не может быть `no_risk`/`low_risk` (матрица уже даёт минимум 45 для `stable/long`).
- `AMM v4` → флаг `deprecated_amm_v4`, минимум `low_risk` (не `no_risk`).
- Если `tvl` неизвестен (`null`) → не включать в топ; в карточке писать `н/д`.

### 4. Уровни

| Score | Уровень | Формулировка |
|---:|---|---|
| 0–19 | `no_risk` | минимальный относительный риск |
| 20–39 | `low_risk` | низкий относительный риск |
| 40–59 | `med_risk` | средний относительный риск |
| 60–100 | `high_risk` | высокий относительный риск |

**Никогда не пиши «безрисковый», «безопасный», «гарантированно».** Даже для `no_risk` пиши «минимальный относительный риск среди выбранных пулов».

### 5. Флаги

| Флаг | Когда ставить |
|---|---|
| `deprecated_amm_v4` | `Amm` в `pooltype` или `programId` начинается с `675kPX` |
| `concentrated_liquidity` | CLMM; цена может выйти из диапазона |
| `stable_pool` | `Stables` в `pooltype` |
| `lst_pool` | `LSTs` в `pooltype` |
| `rwa_pool` | `RWA` в `pooltype` |
| `unverified_token` | Токен не попал в классы stable/blue/LST/RWA |
| `freeze_authority` | `hasFreeze` у long/RWA-лега |
| `token_2022` | `mint.programId` = `TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb` у long/RWA-лега |
| `high_yield` | APR 24ч > 100% |
| `apr_outlier` | APR 24ч > 500% или явно несовместим с TVL/оборотом |
| `reward_dependent` | > 50% APR из rewards |
| `low_turnover` | 24ч объём / TVL < 0.005 |
| `hot_turnover` | 24ч объём / TVL > 3 |
| `apr_spike` | APR 24ч > 2× APR 30д и > 20% |
| `protocol_tvl_drawdown` | TVL Raydium/DefiLlama за 30д < −20% (глобальный флаг, не в score) |
| `tvl_below_floor` | TVL < $100K, но пара запрошена явно |
| `stale_data` | Данным больше 15 минут |
| `symbol_collision` | Несколько токенов с одинаковым символом |
| `geckoterminal_missing` | GeckoTerminal не отдал пул/свечи |

Глобальные флаги (`protocol_tvl_drawdown`, `stale_data`) пиши в `meta.warnings` один раз, а не в `risk_flags` каждого пула.

### 6. Примеры калибровки

Срез **2026-11-27**, данные изменятся; примеры нужны только для проверки логики.

| Пара | TVL | APR 24ч | Asset | Pool | Score | Уровень |
|---|---:|---:|---:|---:|---:|---|
| USD1/USDC (Stables) | $9.9M | 0.65% | 0 | 13 | 13 | `no_risk` |
| USDC/USDT (Stables) | $1.9M | 3.56% | 0 | 17 | 17 | `no_risk` |
| SOL/USDC (AMM v4) | $14.6M | 10.36% | 15 | 19 | 34 | `low_risk` |
| SOL/USDC (CLMM 0.04%) | $5.6M | 33.80% | 15 | 20 | 35 | `low_risk` |
| RAY/USDC (AMM v4) | $5.7M | 6.92% | 15 | 20 | 35 | `low_risk` |
| CC/USDC (CLMM) | $75.9M | 0.01% | 45 | 14 | 59 | `med_risk` |
| NIGHT/USDC (CLMM) | $48.8M | 0.03% | 45 | 12 | 57 | `med_risk` |
| BOME/SOL (AMM v4) | $9.9M | 1.89% | 50 | 20 | 70 | `high_risk` |
| SOL/Fartcoin (AMM v4) | $4.8M | 2.84% | 50 | 20 | 70 | `high_risk` |

Если пример расходится с текущими данными — верь текущим данным и формуле, а не примеру.

---

## Режим `-list`: как выбирать пары

Цель — дать пользователю короткий список, из которого он выберет пару для графика.

Правила формирования:

1. Возьми топ-12 пулов по TVL.
2. Добавь до 4 пулов `no_risk`/`low_risk`, которых ещё нет в списке.
3. Добавь до 4 пулов `high_risk`, которых ещё нет в списке.
4. Дедуплицируй по `pool_id`.
5. Отсортируй по TVL desc.
6. Ограничь `-top` (по умолчанию 20, максимум 50).

Если указан `-list -no_risk` (или другой уровень) — показывай только этот уровень.

Каждая строка должна быть короткой. Пример:

```text
1. SOL/USDC — CLMM 0.04% — TVL $5.6M — APR 33.8% — low_risk — 3ucNos…omsUxv — gecko...
2. USD1/USDC — CLMM 0.01% — TVL $9.9M — APR 0.65% — no_risk — <pool_id_short> — gecko...
```

В файле `pool-radar.md` можно дать полную таблицу; в чате — компактную.

---

## Режим графика: `-<TOKEN/TOKEN>`

### Разбор пары

1. Убери ведущий `-`, раздели по `/`.
2. Приведи к верхнему регистру.
3. Замени `WSOL` на `SOL` для поиска, но сохрани mint.
4. Если есть `@<pool_id>` — ищи точный пул.
5. Иначе ищи все пулы, где символы совпадают в любом порядке.

### Если пара не найдена в выборке

1. Расширь выборку до 200 пулов (8 страниц).
2. Если всё равно нет — используй GeckoTerminal search:
   `https://api.geckoterminal.com/api/v2/search/pools?query=SOL%20USDC&network=solana&page=1`
3. Отфильтруй пулы, где `relationships.dex.data.id` = `raydium` или `raydium-clmm`.
4. Выбери пул с наибольшим `reserve_in_usd`.
5. Если и там нет — предложи ближайшие пары (`SOL/USDT`, `SOL/USDC`) и не выдумывай график.

### Если у пары несколько пулов

Покажи таблицу совпадений:

```text
# | Пул | Тип/комиссия | TVL | APR 24ч | Ссылка
1 | SOL/USDC | CLMM 0.04% | $5.6M | 33.8% | ...
2 | SOL/USDC | AMM v4 | $14.6M | 10.4% | ...
```

По умолчанию строй график для пула с **наибольшим TVL**. В карточке укажи, что есть другие пулы, и как выбрать точный:

```text
Start Pool Radar -SOL/USDC@<pool_id>
```

Если пул с наибольшим TVL — AMM v4, предупреди, что он deprecated, и покажи CLMM-альтернативу, если она есть. Не скрывай её.

Если символы совпадают у разных токенов (например, два `SOL` с разными mint), ставь `symbol_collision` и проси выбрать по mint/pool_id. Не угадывай.

### Таймфреймы и лимиты

| `-tf` | GeckoTerminal | `-days` по умолчанию | Максимум |
|---|---|---|---:|
| `1h` | `ohlcv/hour?aggregate=1` | 7 (168 свечей) | 7 |
| `4h` | `ohlcv/hour?aggregate=4` | 30 (180 свечей) | 30 |
| `1d` | `ohlcv/day?aggregate=1` | 90 | 365 |

Если свечей меньше запрошенного — покажи сколько есть и не выдумывай остальные.

### График

Порядок:

1. **Скриншот GeckoTerminal** — самый простой и точный визуальный источник.
   - `firecrawl_scrape` с `formats: ["screenshot"]`, `waitFor: 5000`, `onlyMainContent: false`, `maxAge: 0`.
   - Скачай PNG сразу: ссылка Firecrawl временная.
   - Сохрани как `chart-<PAIR>.png`.
2. **SVG из OHLCV** — если доступен Python и скрипт `scripts/render_chart.py`.
   - Сохрани OHLCV в `ohlcv-<PAIR>.json`.
   - Запусти:
     ```bash
     python -I scripts/render_chart.py \
       --ohlcv ohlcv-SOL-USDC.json \
       --out chart-SOL-USDC.svg \
       --pair SOL/USDC --tf 1h \
       --source-url "https://www.geckoterminal.com/solana/pools/<pool_id>"
     ```
   - Скрипт печатает JSON-сводку и создаёт SVG.
3. **Sparkline в тексте** — если скрипт недоступен, построй по closes вручную или используй символы `▁▂▃▄▅▆▇█`. Не выдумывай форму: если нет данных, не рисуй.
4. **Ссылка** — обязательна всегда:
   `https://www.geckoterminal.com/solana/pools/{pool_id}`

Если скриншот и SVG не получились, всё равно дай OHLCV-сводку и ссылку. График — не повод выдумывать данные.

### Что показать в карточке

```text
SOL/USDC · Raydium CLMM 0.04%
TVL: $5.6M
APR 24ч: <...>% (fee <...>% + rewards <...>%)
APR 7д/30д: н/д / н/д
Объём 24ч: $12.9M · оборот/TVL: 2.31
Цена: $... (за 7д: +...%)
Свечи: 168 × 1h · объём за период: $...
Риск: low_risk (35/100)
Флаги: concentrated_liquidity
Почему: SOL/USDC, глубокий TVL, но CLMM и повышенный APR.
Источник: https://www.geckoterminal.com/solana/pools/...
```

---

## Выходные файлы

Создавай отдельную папку на запуск:

```text
~/content/pool-radar/YYYY-MM-DD-HHMMSS-pool-radar/
  ├── pool-radar.json
  ├── pool-radar.md
  ├── sources.md
  ├── ohlcv-SOL-USDC.json          (только режим графика)
  ├── chart-SOL-USDC.svg           (если удалось)
  └── chart-SOL-USDC.png           (если удалось)
```

Никогда не пиши в `~/content/posts/` — это папка новостного скилла.

### JSON

Схема: `crypto-pool-radar/v1`. Числа ниже — пример среза 27.11.2026, а не текущие значения; при каждом запуске они пересчитываются.

```json
{
  "schema_version": "crypto-pool-radar/v1",
  "generated_at": "2026-11-27T18:40:00Z",
  "command": "Start Pool Radar -med_risk",
  "mode": "risk_list",
  "universe": {
    "source": "raydium-api-v3",
    "pool_type": "all",
    "pages": 4,
    "pools_scanned": 100,
    "pools_after_filter": 100,
    "tvl_floor_usd": 100000,
    "snapshot_at": "2026-11-27T18:39:30Z"
  },
  "protocol": {
    "name": "Raydium",
    "tvl_usd": 1593376157.11,
    "tvl_source": "raydium-api-v3:/main/info",
    "defillama": {
      "tvl_usd": 809350562,
      "tvl_30d_change_pct": -29.37,
      "source": "https://api.llama.fi/protocol/raydium"
    },
    "volume_24h_usd": 113384615,
    "volume_7d_usd": 1095989028,
    "volume_30d_usd": 4717984085,
    "volume_source": "defillama:/summary/dexs/raydium",
    "sources": [
      {"name": "Raydium API v3", "url": "https://api-v3.raydium.io/main/info"},
      {"name": "DefiLlama", "url": "https://api.llama.fi/protocol/raydium"},
      {"name": "DefiLlama DEX volume", "url": "https://api.llama.fi/summary/dexs/raydium?dataType=dailyVolume&excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true"}
    ]
  },
  "items": [
    {
      "rank": 1,
      "pool_id": "J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61",
      "pair": "CC/USDC",
      "dex": "Raydium CLMM",
      "pool_type": "Concentrated",
      "fee_tier_pct": 0.01,
      "tvl_usd": 75945027.8,
      "apr_24h_pct": 0.01,
      "apr_7d_pct": null,
      "apr_30d_pct": null,
      "fee_apr_24h_pct": 0.01,
      "reward_apr_24h_pct": 0,
      "volume_24h_usd": 287074.4,
      "turnover_24h": 0.0038,
      "risk_tier": "med_risk",
      "risk_score": 59,
      "risk_flags": ["concentrated_liquidity", "low_turnover"],
      "why_tier": "Крупный TVL, но токен CC вне белого списка; CLMM и низкий оборот.",
      "token_a": {"symbol": "CC", "mint": "<mintA>", "class": "long", "tags": []},
      "token_b": {"symbol": "USDC", "mint": "<mintB>", "class": "stable", "tags": ["hasFreeze"]},
      "links": {
        "geckoterminal_pool": "https://www.geckoterminal.com/solana/pools/J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61",
        "raydium_add_liquidity": "https://raydium.io/clmm/create-position/?pool_id=J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61"
      },
      "sources": [
        {"name": "Raydium API v3", "url": "https://api-v3.raydium.io/pools/info/ids?ids=J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61"},
        {"name": "GeckoTerminal", "url": "https://www.geckoterminal.com/solana/pools/J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61"}
      ]
    }
  ],
  "chart": null,
  "meta": {
    "data_freshness_sec": 30,
    "warnings": ["protocol_tvl_drawdown"],
    "not_financial_advice": true
  }
}
```

Для режима графика:

```json
{
  "chart": {
    "pair": "CC/USDC",
    "pool_id": "J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61",
    "timeframe": "1h",
    "candles": 42,
    "from_ts": 1795442400,
    "to_ts": 1795770000,
    "open": 0.075745,
    "high": 0.076293,
    "low": 0.075664,
    "close": 0.076000,
    "change_pct": 0.3372,
    "volume_usd": 1198590.92,
    "sparkline": "▂▆▅▆▆▅▄▆▄▅▆▇▅▃▄▄▆▄▅▁▆▁▂▂▃▃▃▂█▆▆▁▇▄▆▇▅▄▆▄▃▅",
    "source_url": "https://www.geckoterminal.com/solana/pools/J8EME5hpPk8KXbhtUs4c3zPB6zuDRZpxGHsifPKgYv61",
    "chart_svg": "chart-CC-USDC.svg",
    "chart_png": "chart-CC-USDC.png"
  }
}
```

Обязательные поля item:

- `pool_id`, `pair`, `dex`, `pool_type`, `tvl_usd`;
- `apr_24h_pct`, `volume_24h_usd`;
- `risk_tier`, `risk_score`, `risk_flags`, `why_tier`;
- `links.geckoterminal_pool`;
- `sources` (минимум один URL).

Если поле неизвестно — `null`, не выдумывай. Если данных нет — `н/д` в тексте и `null` в JSON.

### Ссылки на Raydium

Формат зависит от типа пула:

- CLMM (`Concentrated`):
  `https://raydium.io/clmm/create-position/?pool_id={pool_id}`
- Standard AMM v4:
  `https://raydium.io/liquidity/increase/?mode=add&pool_id={pool_id}`

Не добавляй ссылку на своп, если не уверен в её формате. Основная ссылка на источник пары — всегда GeckoTerminal pool page.

### `sources.md`

Список всех использованных URL с датой и временем:

```markdown
# Источники

- Raydium API v3, pools list: https://api-v3.raydium.io/pools/info/list?<query> (2026-11-27 18:39 UTC)
- Raydium API v3, pool: https://api-v3.raydium.io/pools/info/ids?ids=<pool_id> (2026-11-27 18:39 UTC)
- DefiLlama: https://api.llama.fi/protocol/raydium (2026-11-27 18:39 UTC)
- GeckoTerminal: https://www.geckoterminal.com/solana/pools/<pool_id> (2026-11-27 18:40 UTC)
```

---

## Таблица отчёта

Колонки:

```text
# | Пара | DEX/тип | Комиссия | TVL | APR 24ч | APR 7д/30д | Объём 24ч | Риск | Флаги | График
```

Форматирование:

- TVL: `$75.9M`, `$1.59B`, `$980K`.
- APR: `0.01%`, `33.8%`, `>1000%`.
- Объём: `$288K`, `$12.9M`.
- APR 7д/30д: `10.4% / 12.1%` или `н/д`.
- Риск: `med_risk (59)`.
- Флаги: до 3, через запятую; остальные — в карточке.
- Ссылка: полная или `gecko` (в чате) / полная (в файле).

В чате таблица может быть широкой. Если не помещается — используй компактные строки:

```text
1. CC/USDC — CLMM 0.01% — TVL $75.9M — APR 0.01% — med_risk (59)
   Флаги: concentrated_liquidity, low_turnover
   https://www.geckoterminal.com/solana/pools/...
```

Для Telegram таблицы не использовать: Telegram не рендерит Markdown-таблицы. Если `-post`, делай список.

---

## Редакционные правила

### Обязательно

- Указывать время снимка данных и источник.
- Писать «по данным Raydium API на …», «по данным GeckoTerminal на …».
- Разделять факт и оценку: «TVL $5.6M» — факт; «низкий относительный риск» — оценка модели.
- Указывать APR, а не называть его APY. Если нужен APY — объясни, что это оценка при определённой частоте реинвеста, и не выдавай за факт.
- Для CLMM упоминать риск выхода цены из диапазона.
- Для стейблов упоминать риск депега и централизации/заморозки.
- Для RWA упоминать риск эмитента, кастодиана и погашения.
- Для long-tail упоминать риск ликвидности, волатильности и возможного rug pull.
- Для `AMM v4` упоминать, что пул устарел и может быть менее безопасным.
- Для высоких APR упоминать, что доходность не гарантирована и может упасть.
- Давать точную ссылку на пул GeckoTerminal.
- Писать «не является инвестиционной рекомендацией» в конце отчёта.

### Запрещено

- «Безрисковый», «безопасный», «гарантированно», «100% доходность».
- «Успей», «последний шанс», «ракета», «туземун».
- Персональные рекомендации: «купи», «зайди в пул», «добавь ликвидность», «продай».
- Прогноз цены токена.
- Выдуманные TVL, APR, объёмы, pool_id, mint-адреса, ссылки.
- Ссылки на фишинговые claim-страницы, seed-фразы, приватные ключи, API-ключи.
- Перепубликация больших таблиц DefiLlama без переработки.
- Смешивание данных Raydium и других DEX без пометки.

### Про APY и APR

Raydium API отдаёт **APR** — простую годовую ставку без компаундирования. Это не то же самое, что APY.

Если пользователь просит APY:

- не подменяй APR на APY;
- предложи оценку `APY ≈ (1 + APR/n)^n − 1`, где `n` — число реинвестов в год, и явно пометь её как оценку;
- для LP доходность зависит от стратегии реинвеста, поэтому точного APY без допущений нет.

---

## Ошибки и деградация

| Ситуация | Что делать |
|---|---|
| Raydium API 429/5xx | Backoff 1/2/4 с, максимум 3 попытки; затем кеш и флаг `stale_data` |
| Raydium `success: false` | Прочитать `msg`, не повторять вслепую, сообщить пользователю |
| `query poolType type error` | Использовать только `all`, `standard`, `concentrated` |
| `query poolType check error` на `list-v2` | Перейти на `/pools/info/list` |
| SSL handshake error | Повторить через 2 с; если не помогло — другой `poolSortField` или кеш |
| APR-выброс с `tvl = 0` | Отбросить пул; не использовать `apr24h` для вселенной |
| GeckoTerminal 429 | Backoff, не больше 10 запросов/мин, кеш 1 мин |
| GeckoTerminal 404 | Попробовать `/search/pools`; затем Birdeye (если ключ); иначе `geckoterminal_missing` |
| Birdeye 401/403 | Ключ отсутствует/неверен; перейти на GeckoTerminal; не повторять |
| DefiLlama 500 | Пропустить контекст, взять `/tvl/raydium`; флаг `defillama_unavailable` |
| Firecrawl 402/429 | Остановиться, сообщить; не повторять запросы |
| Пустой ответ Raydium | Не публиковать пустой список; сообщить, что данных нет |
| Пара не найдена | Показать ближайшие пары; не выдумывать |
| Несколько пулов у пары | Показать все, по умолчанию наибольший TVL |
| Несколько токенов с одним символом | Флаг `symbol_collision`, попросить выбрать по mint/pool_id |
| Нет свечей | Сообщить, дать ссылку, не рисовать график |
| Неизвестный флаг | Спросить, не угадывать |

---

## Лимиты и кеш

- Raydium: ≤ 1 запрос/сек, кеш списка 5 минут.
- GeckoTerminal: ≤ 10 запросов/мин, кеш 1 минута.
- DefiLlama: ≤ 1 запрос/сек, кеш 10 минут.
- Birdeye: 1 запрос/сек на free, 30 000 CU/мес; только по необходимости.
- Firecrawl keyless: суточные лимиты; не тратить на 11 МБ и повторные скрейпы.
- Максимум 50 строк в таблице; больше — только по явному запросу.
- Максимум 3 попытки на один эндпоинт.

---

## Интеграция с `crypto-ai-news-to-social`

Это **отдельный** скилл. Он не меняет новостной скилл.

Правила:

- Не менять frontmatter, пять источников, JSON-схему, правила платформ, команду `Start Search News` и папку `~/content/posts/` существующего скилла.
- Новый скилл активируется только на команды `Start Pool Radar ...`.
- Новый скилл пишет только в `~/content/pool-radar/`.
- Если пользователь просит пост в соцсети из данных пула:
  1. сначала создай `pool-radar.json`;
  2. затем передай его существующему форматтеру как отдельный тип контента;
  3. не вставляй пулы в `Start Search News` и не меняй его источники.
- Если запрос звучит как новость («новости Raydium», «что нового у Raydium») — используй новостной скилл. Если запрос про пулы, TVL, APR, риск, график — используй этот скилл.
- Если оба скилла могли бы сработать, приоритет:
  - новость → `crypto-ai-news-to-social`;
  - аналитика пула → `crypto-dex-pool-radar`.

---

## Чек-лист перед выдачей

- [ ] Команда распознана, режим и флаги понятны.
- [ ] Данные получены из Raydium API v3 и/или GeckoTerminal.
- [ ] Указано время снимка.
- [ ] TVL > 0; пулы с TVL < $100K не попали в топ без пометки.
- [ ] APR не перепутан с APY.
- [ ] APR 7д/30д = `н/д`, если данных нет, а не `0%`.
- [ ] Риск-уровень присвоен по формуле, а не «на глаз».
- [ ] У каждого пула есть `risk_flags` и `why_tier`.
- [ ] Для CLMM указан риск выхода из диапазона.
- [ ] Для long-tail указан риск токена.
- [ ] Для RWA указан риск эмитента.
- [ ] Для AMM v4 указан флаг `deprecated_amm_v4`.
- [ ] Есть точная ссылка GeckoTerminal на пул.
- [ ] Нет слов «безрисковый», «гарантированно», «безопасный».
- [ ] Нет персональных инвестиционных рекомендаций.
- [ ] Нет выдуманных чисел, ссылок, pool_id.
- [ ] JSON соответствует `crypto-pool-radar/v1`.
- [ ] Файлы записаны в `~/content/pool-radar/...`, не в `~/content/posts/`.
- [ ] Добавлена оговорка «не является инвестиционной рекомендацией».

---

## Примеры сценариев

### Сценарий 1. `Start Pool Radar -no_risk`

1. Загрузить 4 страницы по 25 пулов (100 пулов).
2. Отфильтровать TVL < $100K.
3. Классифицировать пары, посчитать score.
4. Отобрать `no_risk` (0–19), отсортировать по score asc, затем TVL desc.
5. Показать таблицу и подпись: «Это минимальный относительный риск среди выбранных пулов, а не отсутствие риска».
6. Сохранить JSON и отчёт.

Пример результата на срезе 2026-11-27: USD1/USDC (13), USDv/USDC (16), USDC/USDT (17), USX/USDC (19). Данные изменятся.

### Сценарий 2. `Start Pool Radar -high_risk -top 10`

1. Та же вселенная.
2. Отобрать `high_risk` (60–100).
3. Отсортировать по score desc, затем TVL desc.
4. Показать 10 самых рискованных с флагами.
5. В `why_tier` указать главную причину: long-tail, AMM v4, низкий оборот, высокий APR и т.п.
6. Предупредить: высокий APR часто компенсирует высокий риск, а не отменяет его.

### Сценарий 3. `Start Pool Radar -list`

1. Собрать топ-12 по TVL.
2. Добавить до 4 `no_risk`/`low_risk` и до 4 `high_risk`.
3. Показать 20 строк с ссылками.
4. Написать, как запросить график.

### Сценарий 4. `Start Pool Radar -SOL/USDC`

1. Найти все пулы SOL/USDC.
2. Показать таблицу совпадений (CLMM 0.04%, AMM v4 и т.д.).
3. Выбрать пул с наибольшим TVL.
4. Загрузить OHLCV 1h за 7 дней.
5. Сделать скриншот GeckoTerminal и/или SVG.
6. Показать карточку, sparkline, риск-блок и точную ссылку.
7. Написать, как выбрать другой пул через `@<pool_id>`.

### Сценарий 5. Пара не найдена

`Start Pool Radar -FOO/BAR`

1. Расширить выборку до 200 пулов.
2. Поискать в GeckoTerminal search.
3. Если нет — ответить: «Пара FOO/BAR не найдена среди пулов Raydium в текущей выборке. Ближайшие: …»
4. Не выдумывать пул, TVL, APR и график.

---

## Ограничения

- Скилл не проверяет смарт-контракты на безопасность.
- Скилл не проверяет юридическую чистоту токена, эмитента или RWA.
- Скилл не гарантирует доходность и не прогнозирует цену.
- Скилл не заменяет Due Diligence.
- Скилл зависит от доступности Raydium API v3, GeckoTerminal и DefiLlama.
- APR и TVL меняются каждую минуту; данные в отчёте — снимок, а не константа.
- Классификация `long` консервативна: если токен не в белом списке, он считается рискованным, даже если это известный проект. Белый список можно расширять вручную.

---

## Приложение: helper-скрипт для SVG

Файл: `scripts/render_chart.py`.

Что делает:

- читает GeckoTerminal OHLCV JSON;
- сортирует свечи по времени;
- считает open/high/low/close, изменение, суммарный объём;
- печатает JSON-сводку и sparkline;
- рисует SVG без внешних зависимостей.

Запуск:

```bash
python -I scripts/render_chart.py \
  --ohlcv ohlcv-SOL-USDC.json \
  --out chart-SOL-USDC.svg \
  --pair SOL/USDC \
  --tf 1h \
  --source-url "https://www.geckoterminal.com/solana/pools/<pool_id>"
```

Если Python или скрипт недоступны — используй скриншот GeckoTerminal и текстовую сводку. Не выдумывай график.
