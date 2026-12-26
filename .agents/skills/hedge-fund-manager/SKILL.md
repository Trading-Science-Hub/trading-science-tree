---
name: hedge-fund-manager
description: Review the user's own Zerodha portfolio through the read-only Kite MCP, the way a hedge fund's investment committee would. Covers holdings, sector exposure, concentration, winners and laggards, risk (volatility, beta to NIFTY 50, drawdown, correlation), the effect of today's market move, limit breaches and a rebalance proposal, plus P/E, dividend yield, analyst targets, news and today's market lists when the optional live-nse-bse MCP (IndianAPI) is connected. Use when asked to analyse my portfolio or holdings, my sector diversification or risk, how today's market affects my holdings, how to reduce volatility, or for a portfolio report. Never places, modifies or cancels orders, GTTs or alerts.
---

# Hedge fund manager (read-only, any agent)

Adapted from "AI Hedge Fund Manager Using Zerodha's MCP & OpenAI" (Kushal Banda, 2025).
Three changes from the article:
- every agent uses its own model (no OpenAI dependency);
- the arithmetic is deterministic (`tst portfolio review`), so no agent computes weights
  or betas in its head;
- order tools are off.

## Hard rules

- **Read only.** Use only these Kite modes:
  - `portfolio`: profile, margins, holdings, positions;
  - `market`: historical, quote, ltp, ohlc, search;
  - `mutual_funds`: holdings;
  - `orders`: list, trades;
  - `session`: status.

  Never call `orders` place/modify/cancel, `gtt` place/modify/delete, `alerts`
  create/modify/delete or `session` logout. Claude Code's gate refuses them anyway
  (gate.yaml `broker:`). If the user asks you to trade, give them the proposal and say
  they place orders themselves in Kite.
- **Personal data.** Never repeat the client ID, name, email or PAN. Snapshots and reports
  go under `groups/trading/projects/trading-india/data/`, which is gitignored. Never
  commit them, paste them into a PR, or put them in STATE.md, the ledger or the
  knowledge graph.
- **No invented numbers.** P/E, dividend yield and news are not in Kite. They come only
  from the optional `live-nse-bse` server (step 2b). Without it, say they are
  unavailable rather than estimating them.

## Steps

1. **Session.** Call `session` mode=status. If it is not authenticated, ask the user to
   authenticate the `kite` server: `/mcp` in Claude Code, or the client's own sign-in
   (docs/kite.md). Kite credentials expire daily at 06:00 IST.
2. **Snapshot.** Use today's IST date `D` and save each result **verbatim** (the JSON
   text the tool returned) under `groups/trading/projects/trading-india/data/kite/D/`:

   | file | call |
   |---|---|
   | `profile.json` | `portfolio` mode=profile |
   | `margins.json` | `portfolio` mode=margins |
   | `holdings.json`, `holdings_1.json`, … | `portfolio` mode=holdings, type=full, limit=500. Page with `from` while `pagination.has_more` |
   | `positions.json` | `portfolio` mode=positions, limit=500 |
   | `mf_holdings.json` | `mutual_funds` mode=holdings |
   | `historical/<TRADINGSYMBOL>.json` | `market` mode=historical, interval=day, from_date = D minus 400 days, to_date = D, one per holding (`instrument_token` is in the holdings rows) |
   | `historical/NIFTY50.json` | the same for NIFTY 50, instrument_token 256265 |

2b. **Market data (optional).** If the `live-nse-bse` server is connected (IndianAPI;
   `ISE_API_KEY` in `.env`, docs/live-nse-bse.md), save these results verbatim under
   `groups/trading/projects/trading-india/data/nse_bse/D/`. Every call counts against the
   user's IndianAPI quota: one per holding, plus four.

   | file | call |
   |---|---|
   | `stock/<TRADINGSYMBOL>.json` | `get_stock_data`, name = the company name (or the symbol), one per holding. Name the file by Kite's trading symbol |
   | `target_price/<TRADINGSYMBOL>.json` | `get_analyst_recommendations`, optional, when the user asks about targets |
   | `trending.json` | `get_trending_stocks` |
   | `52_week_high_low.json` | `get_52_week_high_low` |
   | `price_shockers.json` | `get_price_shockers` |
   | `nse_most_active.json` | `get_nse_most_active` |

   A result that starts with "Error executing" is not saved: it means the key is
   missing or the quota is spent. Say so and go on without market data.
3. **Numbers.** Run `uv run tst portfolio review`. Optionally land the snapshot first with
   `uv run tst portfolio land`, which runs dlt and then the dbt portfolio marts, and then
   run `uv run tst portfolio review --warehouse`. Both write
   `data/reports/portfolio/D.md` and `D.json`.
4. **Committee.** Read the JSON and write the memo from it. Each role writes a short
   section. In Claude Code, the `hedge-fund-manager` subagent can run steps 1 to 4 alone.
   - **Analyst:** winners and laggards with their return on cost; unusual moves today;
     the holdings that moved against their beta-implied move (⚑ in the report) and why
     that may matter. With market data: P/E, P/B, dividend yield and ROE by holding, the
     book's P/E and yield, analyst targets, the headlines, and which holdings are on
     today's lists (top losers, price shockers, 52-week highs).
   - **Risk manager:** breaches of `config/portfolio_policy.yaml` (single name, sector,
     volatility, number of names); concentration (HHI, effective names); correlated
     pairs, which are one bet held twice; beta and drawdown against NIFTY 50.
   - **Portfolio manager:** the proposal (method, trades, turnover, NSE costs, volatility
     and beta after). Name the cash left over when caps can't be met.
   - **Head of desk:** three to five priorities in plain words, and what would change
     the view.
5. **Answer the user's actual question** from the same JSON. Examples:
   - "which sector dragged my portfolio today?";
   - "compare my portfolio to the NIFTY 50";
   - "how do I reduce volatility without hurting returns?" (point to the proposal's
     volatility after, and say a lower-volatility book has no return guarantee).

   Every figure you quote must be in the report.
6. **Close with the disclaimer** from the report: read-only, not investment advice, and
   nothing was sent to Kite.

IndianAPI's numbers are quoted as IndianAPI reports them on the as-of date in the
report; `fundamentals.per_holding[*].matched` names the field each came from. They are
point-in-time and never feed a backtest.

## Desk research

If `TST_DATA_MODE` is `yahoo` and the desk has validated strategies, you may mention where
a holding agrees or disagrees with the desk's latest signals (`STATE.md`, `tst mcp` →
`verdicts`). Synthetic research says nothing about real holdings, so never apply it to
them.

## Scheduled reports

The article's "while I sleep" report is a scheduled run of this skill by an agent with an
authenticated Kite session. In Claude Code use `/schedule` or `/loop`; elsewhere use the
client's own scheduler. Kite asks for login again after its daily 06:00 IST expiry, so an
unattended run may stop at step 1. It then reports that, and does nothing else.
