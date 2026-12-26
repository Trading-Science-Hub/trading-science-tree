# Live NSE/BSE market data (Live-NSE-BSE MCP over IndianAPI)

[whatifnse/Live-NSE-BSE-MCP](https://github.com/whatifnse/Live-NSE-BSE-MCP), a fork of
GirishKumarDV's server, is an MCP server over [IndianAPI](https://indianapi.in/)'s
stock market API. It supplies what Kite doesn't: company fundamentals, analyst targets,
news, and the day's market lists. Every one of its 14 tools is a read. It is pinned in
`vendor.lock.json` with the other upstreams (ADR-0011).

| group | tools |
|---|---|
| market data | `get_stock_data`, `get_trending_stocks`, `get_52_week_high_low`, `get_nse_most_active`, `get_bse_most_active`, `get_price_shockers` |
| research | `search_industry`, `get_analyst_recommendations`, `get_stock_forecasts`, `get_historical_data`, `get_historical_stats` |
| investments | `search_mutual_funds`, `get_mutual_funds`, `get_commodities` |

## 1. Connect it

1. Get an IndianAPI key at [indianapi.in](https://indianapi.in/) (Stock Market API).
2. Put it in `.env`, which is gitignored and never read by agents:

   ```bash
   ISE_API_KEY=...
   ```

3. Approve the `live-nse-bse` server in your agent. It is in `.mcp.json` for Claude Code,
   and `tst agents sync` generates it for Gemini CLI, Qwen Code, Cursor and VS Code /
   Copilot. Other clients run the same command:

   ```bash
   uv run tst vendor serve Live-NSE-BSE-MCP            # stdio MCP server
   uv run tst vendor serve Live-NSE-BSE-MCP --warm     # build its environment once, ahead of time
   uv run tst vendor serve Live-NSE-BSE-MCP --dry-run  # show the command and environment names
   ```

What `tst vendor serve` does, and why:

| step | why |
|---|---|
| uv builds the package from the upstream's git URL **at the pinned commit**, in an isolated, throwaway environment | the reviewed code runs, never a moved branch, and `vendor/` is never executed |
| the process starts in an empty temporary directory | the upstream loads `.env` from its working directory and would otherwise read every secret in this repository's `.env` |
| its environment is PATH, HOME, uv's settings, `ISE_API_KEY` and nothing else | it gets no other key from your shell or `.env` |
| Python runs in isolated mode (`-I`) | no `PYTHONPATH` or user site-packages leak in |
| `ISE_API_BASE_URL` is fixed to `https://stock.indianapi.in` | the only host it calls |

The first start builds the environment. That can take longer than a client's startup
timeout, so run `--warm` once first. Each tool call spends IndianAPI quota.

## 2. Use it in a portfolio review

The `hedge-fund-manager` skill (step 2b) saves results verbatim under
`groups/trading/projects/trading-india/data/nse_bse/<IST date>/`:

```text
stock/<SYMBOL>.json         get_stock_data, one per holding, named by Kite's trading symbol
target_price/<SYMBOL>.json  get_analyst_recommendations (optional)
trending.json               get_trending_stocks
52_week_high_low.json       get_52_week_high_low
price_shockers.json         get_price_shockers
nse_most_active.json        get_nse_most_active
bse_most_active.json        get_bse_most_active (optional)
<other>.json                any other tool: landed as a document
```

`uv run tst portfolio review` attaches the market snapshot taken on or before the Kite
snapshot's date (`--market DIR` picks one) and adds:

| section | content |
|---|---|
| valuation and income | P/E, P/B, dividend yield, ROE and analyst target against price, per holding. The book's P/E (weighted harmonic mean over names with positive earnings) and dividend yield (weighted mean), each with its coverage. Loss-making names |
| on today's market lists | holdings on the trending gainers or losers, 52-week highs or lows, most-active and price-shocker lists, matched by ticker or company name. The market's top gainers and losers |
| in the news | up to three headlines per holding |
| sectors | a holding outside the desk's 30-stock universe gets a sector from IndianAPI's industry (`seeds/industry_sector_map.csv`), so sector caps include it |
| gaps | holdings without fundamentals, companies without a P/E, and market data older than the Kite snapshot |

IndianAPI's payloads are not versioned, so no field name is hard-coded. Every value
lands in long form, and `seeds/fundamental_metric_map.csv` decides which field is the
P/E, the dividend yield and so on. Rules have priorities (a trailing-twelve-month P/E
beats a fiscal-year one), and some sections are excluded (peers, statements by year,
forecasts). dbt and the review read the same seed, and a test checks that DuckDB's and
Python's regular expressions agree on it. The report names the field each number came
from (`matched`). To change a rule, edit the seed and its tests.

## 3. Data model

| layer | objects |
|---|---|
| dlt source `nse_bse` | `nse_bse_stock_metrics` (FundamentalMetric), `nse_bse_news` (NewsItem), `nse_bse_market_movers` (MarketMover), `nse_bse_documents` (MarketDataDocument) |
| dbt staging | `stg_nse_bse__stock_metrics`, `__news`, `__market_movers`, `__documents` |
| dbt marts | `fct_stock_fundamentals_daily` (CompanyFundamentals), `fct_market_movers_daily`, `fct_stock_news` |
| semantic layer | `median_pe_ratio`, `mean_dividend_yield`, `companies_with_fundamentals`, `market_list_appearances`, `mean_listed_percent_change` |

`uv run tst portfolio land` lands both sources and builds `tag:portfolio` and
`tag:live_market`. `tst run` lands any snapshots during ingest.

## 4. Limits

- **Point in time.** A snapshot is what IndianAPI said on that day. It never feeds a
  backtest, which would need the history as it was known then.
- **As reported.** Units follow IndianAPI. Yields and ROE arrive as percentages and
  become fractions. Market cap is in INR crore, as reported.
- **Licensed data.** IndianAPI's terms govern it. It stays under the gitignored `data/`.
- **Upstream quirks at the pin.** The `ise-mcp-stdio` console script points at an async
  function and does nothing, so the launcher runs `python -m ise_mcp.stdio_server`. The
  default base URL has a trailing slash that doubles the path separator, so the launcher
  sets the URL without it.
