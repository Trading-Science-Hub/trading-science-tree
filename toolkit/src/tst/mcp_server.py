"""`tst mcp`: the desk as an MCP server, so any MCP-capable agent can read it.

Read-only by design. It answers from the committed state (STATE.md, the research
ledgers, the knowledge graph, the OKF bundle, the strategy registry), so Claude
Code, Gemini CLI, Codex, Qwen Code or a local Ollama front-end all see the same
desk. Research cycles run through `tst loop run`, never through this server.

Register it (already in .mcp.json):  `uv run tst mcp`  (stdio).
Needs the optional extra: `uv sync --extra mcp`.
"""

from __future__ import annotations

import json

from tst import paths
from tst.kg import build as kg

GROUP, PROJECT = "trading", "trading-india"


def _ledger(mode: str) -> list[dict]:
    f = paths.project_dir(GROUP, PROJECT) / "research" / mode / "ledger.jsonl"
    if not f.exists():
        return []
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> None:
    try:  # mcp >= 2 renamed FastMCP to MCPServer; same decorator and run() API
        from mcp.server.mcpserver import MCPServer as Server  # noqa: PLC0415
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as Server  # noqa: PLC0415
        except ImportError as exc:
            raise SystemExit("the MCP server needs the optional extra: uv sync --extra mcp") from exc

    app = Server("trading-science-desk")
    try:
        from mcp.types import ToolAnnotations  # noqa: PLC0415
        read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    except ImportError:
        read_only = None

    @app.tool(annotations=read_only)
    def desk_state() -> str:
        """The desk's current state: last cycle, ledger head, leaderboard, portfolio (STATE.md)."""
        f = paths.root() / "STATE.md"
        return f.read_text(encoding="utf-8") if f.exists() else "No research cycle has run yet."

    @app.tool(annotations=read_only)
    def verdicts(mode: str = "synthetic") -> list[dict]:
        """Every strategy verdict in a data mode's ledger (synthetic | yahoo), latest last."""
        return [{k: r.get(k) for k in ("strategy_id", "revision", "outcome", "failed_stage", "reasons", "at")}
                for r in _ledger(mode) if r.get("kind") == "verdict"]

    @app.tool(annotations=read_only)
    def strategy(strategy_id: str, mode: str = "synthetic") -> dict:
        """A strategy's spec (hypothesis, reference, params, grid, features) and its ledger trials."""
        from trading_india.strategies.library import REGISTRY  # noqa: PLC0415
        s = REGISTRY.get(strategy_id)
        if s is None:
            return {"error": f"unknown strategy; known: {sorted(REGISTRY)}"}
        trials = [{k: r.get(k) for k in ("stage", "verdict", "metrics", "reasons", "window")}
                  for r in _ledger(mode) if r.get("strategy_id") == strategy_id and r.get("kind") == "trial"]
        return {"strategy_id": s.strategy_id, "family": s.family, "title": s.title,
                "hypothesis": s.hypothesis, "rationale": s.rationale, "reference": s.reference,
                "card_id": s.card_id, "rebalance": s.rebalance, "params": s.params,
                "param_grid": s.param_grid, "features": list(s.features),
                "requires_fno": s.requires_fno, "revision": s.revision, "trials": trials}

    @app.tool(annotations=read_only)
    def kg_query(name: str, depth: int = 1) -> dict:
        """Neighbourhood of a knowledge-graph node (model, metric, concept, strategy, column…)."""
        data = kg.load_graph(GROUP, PROJECT)
        res = kg.neighbours(data, name, depth=max(0, min(depth, 2)))
        return {"seeds": res["seeds"],
                "nodes": [{k: n[k] for k in ("id", "kind", "name", "layer")} for n in res["nodes"]][:200],
                "edges": [{k: e[k] for k in ("src", "dst", "kind")} for e in res["edges"]][:400]}

    @app.tool(annotations=read_only)
    def ontology_concept(name: str) -> str:
        """The OKF page for an ontology class of this group (properties, roles, relations)."""
        f = paths.group_dir(GROUP) / "okf" / "concepts" / f"{name}.md"
        return f.read_text(encoding="utf-8") if f.exists() else f"No group concept {name!r}."

    @app.tool(annotations=read_only)
    def acceptance_criteria() -> dict:
        """The pre-registered pass bars every strategy revision is judged against (gate.yaml)."""
        return paths.load_yaml(paths.root() / "gate.yaml").get("research", {})

    app.run()
