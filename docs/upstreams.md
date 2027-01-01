# Upstreams

Eight repositories are pinned in `vendor.lock.json` and fetched read-only into `vendor/`
by `uv run tst vendor fetch`. They are **data to this repository**: read, parsed or
referenced, never imported or executed by the pipeline. Two of them run, each only
through its launcher and at its pin, never from `vendor/`:

- **Live-NSE-BSE-MCP** is an MCP server. `tst vendor serve` runs it for an agent, built
  from the upstream URL into an isolated environment (ADR-0011).
- **data-platform** is the platform this group is built for. `tst platform` runs its `pf`
  engine in a throwaway workspace: a clone at the pin, this group exported into it,
  and the platform's own locked environment (ADR-0012, docs/platform.md).

| upstream | pinned | licence | what this repo uses | how |
|---|---|---|---|---|
| [whatifnse/ath-quant-desk](https://github.com/whatifnse/ath-quant-desk) | `ff3126d5` | MIT | desk charter, roles, R/B/V1–V6 pipeline, idea-card and lead templates; AlgoTradingHub remote MCP | `loop/stages.py` implements the stages; `.claude/agents/*` adapt the roles; `.mcp.json` registers `algotradinghub` |
| [whatifnse/india-day-trader-skill](https://github.com/whatifnse/india-day-trader-skill) | `7417a8f0` | MIT | 11 Claude skills for NSE/BSE intraday work (scanner, analyst, entry, exit, risk, news, insiders, budget, broker, alerts, time machine) | install as a Claude Code plugin from `vendor/india-day-trader-skill` (its `.claude-plugin` marketplace); not copied into `.claude/skills` |
| [whatifnse/awesome-claude-trading](https://github.com/whatifnse/awesome-claude-trading) | `4c1ddb2f` | MIT code + CC BY 4.0 text | 44 strategy cards across 7 asset classes | parsed by the `strategy_library` dlt source into `stg_strategy_library__strategy_cards`; each row keeps its path and commit; strategies link to cards in the knowledge graph |
| [whatifnse/Vibe-Trading](https://github.com/whatifnse/Vibe-Trading) | `e3cc15a0` | MIT | multi-market research agent with an MCP server | optional `vibe-trading` server in `.mcp.json` (`uvx --from vibe-trading-ai vibe-trading-mcp`) |
| [whatifnse/OpenBar](https://github.com/whatifnse/OpenBar) | `29fa77b5` | MIT | local market terminal with an HTTP MCP endpoint | optional `openbar` server in `.mcp.json` (`http://127.0.0.1:19836/mcp`, `OPENBAR_API_KEY`) |
| [whatifnse/kite-mcp-server](https://github.com/whatifnse/kite-mcp-server) | `a9a2957a` | MIT | Zerodha's Kite MCP: tool modes, response shapes, client setup | its tool reference defines the read-only modes in `gate.yaml` `broker:`; agents connect to the hosted `kite` server at `mcp.kite.trade` (docs/kite.md, ADR-0010) |
| [whatifnse/Live-NSE-BSE-MCP](https://github.com/whatifnse/Live-NSE-BSE-MCP) | `75cedc20` | MIT | MCP server over IndianAPI: fundamentals, analyst targets, news, market lists, mutual funds, commodities | `live-nse-bse` server in `.mcp.json`, run by `tst vendor serve`; its saved results land through the `nse_bse` dlt source (docs/live-nse-bse.md, ADR-0011) |
| [Atomz-org/data-platform](https://github.com/Atomz-org/data-platform) | `89817c79` | Apache-2.0 | the platform this group is built for: the `pf` engine (ontology conformance, knowledge graph, impact analysis, architecture and harness maps, loops, governance, DORA evidence, Dagster) and the checks it runs on every pull request | `tst platform` runs `pf` at the pin with this group exported into an isolated workspace; CI runs the platform's pull-request checks through it (docs/platform.md, ADR-0012) |

The documentation sites [vibetrading.wiki](https://vibetrading.wiki/home/) and
AlgoTradingHub's [connect-your-ai](https://algotradinghub.io/docs/connect-your-ai) guide
describe the two MCP integrations. The optional servers run third-party code. Claude
Code asks before it starts a project-scoped MCP server the first time; approve only
the ones you use.

## Why pinned clones and not submodules (yet)

This repository was created with git's **SHA-256** object format; the upstreams are
SHA-1. Git refuses to record a SHA-1 submodule in a SHA-256 superproject ("cannot add a
submodule of a different hash algorithm"). Mixing the two needs a git built with
compatibility-hash support. So the pins live in `vendor.lock.json`, and
`tst vendor fetch` clones each upstream at its exact commit (ADR-0009).

Options, for a maintainer to choose:

1. **Recreate the repository as SHA-1**, the GitHub default. Then run
   `uv run tst vendor fetch --submodules` and delete the `vendor/` line from
   `.gitignore`. The pins become real submodules with the same commits.
2. **Keep pinned clones.** Nothing breaks: CI fetches at the pins, and the weekly
   `vendor-drift` workflow reports movement.
3. **Mirror the upstreams as SHA-256 repositories** in the organization and submodule
   the mirrors. This works, but it means maintaining mirrors.

## Moving a pin

`vendor.lock.json` is a maintainer path: the gate hook refuses an agent's edit, and the
PR report marks it REVIEW. To bump one:

```bash
uv run tst vendor status                          # locked → current, commits behind, adopted paths changed
git -C vendor/<name> fetch && git -C vendor/<name> checkout <new-sha>
uv run tst vendor lock <name>                     # human only
uv run tst run --stages ingest transform          # re-parse cards; then review the diff
```

Re-read the adopted paths that changed (`tst vendor status` lists them) before merging:
new upstream content is new untrusted input.

## Attribution

See `NOTICE`. The strategy cards are CC BY 4.0. The credit line is "Based on
awesome-claude-trading by @RitOnchain
(https://github.com/RitOnchain/awesome-claude-trading)". The cards are parsed into
fields with their text unchanged.
