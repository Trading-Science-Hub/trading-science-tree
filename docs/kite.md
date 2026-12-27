# Zerodha Kite: read-only portfolio review for every agent

The desk can read **your own** Zerodha account through Zerodha's official Kite MCP server.
It reviews the account the way a hedge fund's investment committee would. The idea comes
from Kushal Banda's "AI Hedge Fund Manager Using Zerodha's MCP & OpenAI" (2025). It is
rebuilt here so that:

- any agent can run it (Claude, Codex, Gemini, Qwen, Cursor, Copilot and others), each on
  its own model;
- the numbers come from tested code (`tst portfolio review`), not from a model's mental
  arithmetic;
- it **cannot trade**. Order, GTT and alert tools are refused, and you place any order in
  Kite yourself (ADR-0010).

```mermaid
flowchart LR
  K["Kite MCP<br/>mcp.kite.trade · OAuth"]:::ext -- "read modes only<br/>(gate.yaml broker:)" --> A["any agent<br/>hedge-fund-manager skill"]:::agent
  A -- "saves results verbatim" --> S[("data/kite/&lt;date&gt;/*.json<br/>gitignored")]:::data
  S --> R["tst portfolio review<br/>numbers + proposal"]:::code
  S -- "tst portfolio land" --> D["dlt kite source → dbt<br/>portfolio marts + metrics"]:::code
  D --> R
  R --> M["memo for a human<br/>data/reports/portfolio/"]:::data
  classDef ext fill:#fef3c7,stroke:#d97706
  classDef agent fill:#ede9fe,stroke:#7c3aed
  classDef data fill:#e0f2f1,stroke:#00897b
  classDef code fill:#dbeafe,stroke:#2563eb
```

## 1. Connect the Kite MCP in your agent

The server is `https://mcp.kite.trade/mcp` (streamable HTTP). You sign in to Kite in the
browser through OAuth. No API key is needed, and nothing goes into `.env`. Kite
credentials expire daily at 06:00 IST, after which you sign in again. The connection
guides for each client are pinned in `vendor/kite-mcp-server/docs/02-clients/` (after
`uv run tst vendor fetch`).

| agent | configuration | read-only guard |
|---|---|---|
| Claude Code | `.mcp.json` (committed). Run `/mcp` and choose **Authenticate** for `kite` | `tst gate hook` allows only the modes in `gate.yaml` `broker:`; the `hedge-fund-manager` subagent has no order tools |
| Gemini CLI | `.gemini/settings.json` (generated) | `excludeTools: [orders, gtt, alerts, open_kite_view]` |
| Qwen Code | `.qwen/settings.json` (generated) | the same `excludeTools` |
| Cursor | `.cursor/mcp.json` (generated) | instructions (AGENTS.md rule 1); disable the `orders`, `gtt` and `alerts` tools in Cursor's MCP settings |
| VS Code / GitHub Copilot | `.vscode/mcp.json` (generated) | instructions (copilot-instructions.md rule 1); untick `orders`, `gtt` and `alerts` in the tools picker |
| Codex CLI | user-level only: `codex mcp add kite --url https://mcp.kite.trade/mcp`, then `codex mcp login kite` | instructions (AGENTS.md rule 1) |
| Claude Desktop, others | the `mcp-remote` bridge: `{"command": "npx", "args": ["-y", "mcp-remote", "https://mcp.kite.trade/mcp"]}` | instructions |
| Grok, Kiwi/Kimi, Ollama front-ends | if the client speaks MCP, use the bridge above. If not, run `tst portfolio review` on a snapshot another agent saved | instructions |

Kite asks for your approval before any order, unless you have explicitly allowed future
orders from that client. That is the last safeguard for clients with no guard of their
own: don't allow future orders. For a server that cannot trade at all, self-host
`kite-mcp-server` with `EXCLUDED_TOOLS=orders,gtt,alerts`. That needs your own Kite
Connect app, and it runs outside this repository, which never executes upstream code.

The other agents' configs are generated from `.mcp.json` by `tst agents sync`
(`agents.yaml` `mcp:`). Add an MCP server once, in `.mcp.json`, and every agent gets it.

## 2. Run a review

Ask any agent: *"Analyse my portfolio"*, *"How does today's market affect my holdings?"*
or *"How do I reduce volatility without hurting returns?"*. The `hedge-fund-manager` skill:

1. checks the Kite session (`session` mode=status);
2. saves each read result verbatim under
   `groups/trading/projects/trading-india/data/kite/<IST date>/`:

   ```text
   profile.json        portfolio mode=profile
   margins.json        portfolio mode=margins
   holdings.json …     portfolio mode=holdings, type=full (one file per page)
   positions.json      portfolio mode=positions
   mf_holdings.json    mutual_funds mode=holdings
   historical/<SYMBOL>.json, historical/NIFTY50.json   market mode=historical, interval=day
   ```

3. with the optional `live-nse-bse` server connected, saves IndianAPI fundamentals and
   the day's market lists under `data/nse_bse/<IST date>/` ([live-nse-bse.md](live-nse-bse.md));
4. runs `uv run tst portfolio review`;
5. writes the committee memo (analyst, risk manager, portfolio manager, head of desk)
   from the report's JSON.

By hand:

```bash
uv run tst portfolio status                 # which snapshots exist
uv run tst portfolio review                 # latest snapshot → data/reports/portfolio/<date>.md/.json
uv run tst portfolio land                   # land snapshots with dlt, build the portfolio marts
uv run tst portfolio review --warehouse     # the same review from the marts
```

## 3. What the review reports

| section | from |
|---|---|
| value, cost, unrealised and day P&L, cash, mutual funds | holdings, margins, MF holdings |
| allocation, sector exposure, HHI, effective names | holdings plus the desk's sector map. A name outside the 30-stock universe takes its sector from IndianAPI's industry when a Live-NSE-BSE snapshot has it, and is *Unclassified* otherwise |
| winners, laggards, unusual day moves | return on cost, Kite's day change |
| volatility, beta to NIFTY 50, drawdown, 1M/3M against NIFTY 50 | Kite daily candles (one year) |
| correlated and anti-correlated pairs | the same candles |
| today's move: beta-implied against actual, per holding | NIFTY 50's last session and each beta |
| breaches | `config/portfolio_policy.yaml`: single name 15%, sector 35%, volatility 18%, at least 8 names |
| rebalance proposal | inverse volatility (or HRP) within the caps. Turnover, NSE delivery costs, volatility and beta after. When the caps can't all be met, the rest is shown as cash; a cap is never broken |
| valuation, income, news, market lists | only with a Live-NSE-BSE snapshot (IndianAPI): P/E, P/B, dividend yield, ROE and analyst targets per holding, the book's P/E and yield, headlines, and which holdings are on today's lists ([live-nse-bse.md](live-nse-bse.md)) |
| gaps | without that snapshot, P/E, dividend yield and news are reported as unavailable, never estimated; holdings without history; unclassified sectors |

The limits are a maintainer path in `gate.yaml`, so an agent can't loosen them.

## 4. Data model

The `kite` dlt source (`src/trading_india/sources/kite.py`) lands the snapshots into the
`kite` schema:
- `kite_profile`: BrokerAccount, entitlements only;
- `kite_margins`: FundsSnapshot;
- `kite_holdings` and `kite_mf_holdings`: Holding;
- `kite_positions`: Position;
- `kite_candles`: PriceBar;
- `kite_orders` and `kite_trades`: BrokerOrder and Trade, the day's orders and fills;
- `kite_mf_orders`, `kite_mf_sips` and `kite_gtt_triggers`: MutualFundOrder,
  MutualFundSip and GttTrigger.

A Kite Connect pull (section 6) saves files for every one of these tables. The MCP's read
modes cover all of them except fund orders and SIPs.

dbt builds `staging/kite/*` and then `marts/portfolio/`:
- `dim_broker_accounts`;
- `fct_portfolio_holdings_daily`, with weight, sector and desk-universe membership;
- `fct_portfolio_positions_daily` (net view);
- `fct_account_funds_daily`;
- `fct_broker_prices_daily`;
- `fct_mf_holdings_daily`, valued at the fund's last NAV;
- `fct_broker_orders` and `fct_broker_trades`;
- `fct_mf_orders`, `fct_mf_sips_daily` and `fct_gtt_triggers_daily`.

`semantic/sem_portfolio.yml` defines the metrics. Snapshot values are semi-additive: they
add across holdings and take the latest snapshot over time. These are
`portfolio_market_value`, `portfolio_unrealised_pnl`, `portfolio_return_on_cost`,
`holdings_count`, `mf_market_value`, `available_cash`, `open_positions` and `active_sips`.
Activity adds up over days: `orders_placed`, `order_completion_rate`, `fills`,
`traded_value`, `mf_orders_count` and `mf_invested_amount`. The classes and relations are in
`groups/trading/ontology/extension.yaml`, and the knowledge graph holds the schema,
never the data.

## 5. Privacy

- `data/` is gitignored: snapshots and reports are never committed.
- The profile lands entitlements only. The client ID, name, email and avatar are dropped
  before the warehouse.
- The account is keyed by `account_ref`, a SHA-256 of the client ID with a local salt
  (`data/kite/.account_salt`). It is a reference, not anonymisation.
- Set `KITE_USER_ID` in your `.env` to refuse snapshots of any other account.
- Agents never repeat a client ID, name, email or PAN, and never put holdings in a PR,
  `STATE.md`, the ledger or the graph (CLAUDE.md rule 7).

The review describes your own data. It is not investment advice: past prices do not
predict returns, and a proposal is a starting point for your own decision.

## 6. Daily pull with GitHub Actions (Kite Connect)

The MCP reads the account when you ask an agent. The `kite-daily` workflow reads it every
trading day by itself, through Kite Connect, with the same rule: GET requests only, to
the endpoints in `gate.yaml` `broker.kite_connect` (ADR-0015). It pulls the profile,
funds, holdings, positions, orders, trades, fund holdings, fund orders, SIPs, GTTs and a
daily-candle history for each holding and NIFTY 50. It lands the pull, builds the
portfolio marts and writes the review.

```mermaid
flowchart LR
  U["you, each trading day<br/>tst kite login --push"]:::agent -- "today's token" --> E[("kite environment<br/>main only")]:::data
  E --> J["kite-daily · 17:00 IST<br/>tst kite pull → land → review"]:::code
  J -- "statuses and counts" --> L["public log"]:::ext
  J -- "age-encrypted, 30 days" --> A[("artifact kite-&lt;date&gt;")]:::data
  A -- "tst kite runs" --> D[("data/kite/ · data/reports/portfolio/<br/>on your machine")]:::data
  classDef ext fill:#fef3c7,stroke:#d97706
  classDef agent fill:#ede9fe,stroke:#7c3aed
  classDef data fill:#e0f2f1,stroke:#00897b
  classDef code fill:#dbeafe,stroke:#2563eb
```

Kite Connect has no password login, and nothing here asks for one. Each morning you sign
in to Kite in your own browser. The session's token works until about 06:00 IST the next
day.

### Set it up once

1. Create a Kite Connect app at <https://developers.kite.trade/apps>. Set its redirect
   URL to `http://127.0.0.1:5010/`. Daily candles need the historical-data add-on;
   without it the pull records them as skipped and the review computes no volatility or
   beta.
2. Copy `secrets.example.toml` to `secrets.toml` at the repository root. It is gitignored,
   and the gate refuses an edit to it. Fill in `api_key` and `api_secret`, and
   optionally `user_id`: then a pull of any other account is refused.
3. Make an age key pair (`brew install age`, or your system's package):
   `age-keygen -o ~/.config/age/kite.txt`. Put the printed public key (`age1…`) in
   `secrets.toml` as `age_recipient`. Without one, the job keeps nothing.
4. Create the `kite` environment and let only `main` deploy to it:

   ```bash
   R=Trading-Science-Hub/trading-science-tree
   gh api -X PUT "repos/$R/environments/kite" \
     -F 'deployment_branch_policy[protected_branches]=false' \
     -F 'deployment_branch_policy[custom_branch_policies]=true'
   gh api -X POST "repos/$R/environments/kite/deployment-branch-policies" -f name=main
   ```

### Each trading day

```bash
uv run tst kite login --push     # sign in to Kite in the browser that opens
```

This saves the token in `secrets.toml` and sets the `kite` environment's secrets:
`KITE_API_KEY`, `KITE_ACCESS_TOKEN`, `KITE_ACCOUNT_SALT` (so `account_ref` matches your
own warehouse) and, if set, `KITE_USER_ID`. It also sets the variable
`KITE_AGE_RECIPIENT`, a public key. The API secret never leaves your machine. At 17:00
IST the job runs; `gh workflow run kite-daily.yml` runs it sooner. On a day you do not
sign in, Kite refuses yesterday's token and the run fails, naming the login.
`uv run tst kite pull` does the same pull on your machine, into `data/kite/`.

### Get the results

```bash
uv run tst kite runs             # the last 5 runs: download, decrypt, unpack
uv run tst portfolio land && uv run tst portfolio review --warehouse
```

`tst kite runs` downloads each run's artifact with `gh`. It decrypts the artifact with
your age identity and unpacks it into `data/kite/<date>/` and `data/reports/portfolio/`,
with the build's log beside the report. It writes only snapshot and report files and
never replaces one already there, such as an MCP snapshot.

### What is public, and what is not

The repository is public, and so are its workflow logs and artifacts. The job prints
endpoint statuses and row counts only. Daily candles show as one line with a count,
because an instrument token names a holding. The build's output goes to a file inside the
encrypted artifact, not to the log. The job's own token can only read the repository, and
the checkout keeps no credentials.

GitHub's runners have no fixed IP address. Kite asks for a registered static IP only to
place orders, and this job places none. If Kite ever requires one for reads, run
`tst kite pull` on your own machine instead.

To stop it: `gh workflow disable kite-daily.yml`. To cut access at once, log out of Kite
everywhere, or regenerate the app's API secret, and run
`gh secret delete KITE_ACCESS_TOKEN --env kite`.
