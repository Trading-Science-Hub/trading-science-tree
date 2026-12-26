"""`tst pr report`: one comment per PR that says what it touches, what that reaches, and whether it is safe.

Modelled on data-platform's `pf pr report` (the `<!-- pf-pr-report -->` comment on every
PR there): a verdict, a lineage diagram, the projects touched with their blast radius
and exposure owners, the gate, conformance, vendored upstreams, and a footer with the
loop-readiness score. This repo adds what a research desk needs on top: the agent-context
sync state, the research-ledger delta (new trials, verdicts, chain integrity), a
pre-registration check on the acceptance criteria, and the knowledge-graph diff.

Run in a checkout of the PR head: `tst pr report --base origin/main --out-md r.md --out-json r.json`.
The workflow (.github/workflows/pr-report.yml) upserts the markdown as one comment
(found by its marker), uploads the JSON, and fails the job when the verdict is BLOCK.
"""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from tst import agents_sync, gate, paths, vendor
from tst import stack as pr_stack
from tst.kg import build as kg
from tst.ontology import okf
from tst.ontology.validate import validate

MARKER = "<!-- tst-pr-report -->"
CLASSDEFS = """\
  classDef pr fill:#e6e6fa,stroke:#6a5acd,color:#1f1f3d
  classDef platform fill:#dbeafe,stroke:#2563eb,color:#0b1f4d
  classDef project fill:#e0f2f1,stroke:#00897b,color:#0b3d38
  classDef node fill:#f5f5f4,stroke:#a8a29e,color:#292524
  classDef model fill:#ede9fe,stroke:#7c3aed,color:#2e1065
  classDef metric fill:#fef3c7,stroke:#d97706,color:#451a03
  classDef exposure fill:#fce7f3,stroke:#db2777,color:#500724
  classDef strategy fill:#ecfccb,stroke:#65a30d,color:#1a2e05
  classDef vendor fill:#e8e7e2,stroke:#898781,color:#2b2a27
  classDef good fill:#d5f2d5,stroke:#0ca30c,color:#063806
  classDef warning fill:#fdeccb,stroke:#fab219,color:#3d2a00
  classDef critical fill:#f6d8d8,stroke:#d03b3b,color:#4a0d0d
  classDef grp fill:#fafaf9,stroke:#d6d3d1,stroke-dasharray:4 3"""

# (layer, glob, severity when touched). First match wins; order matters.
LAYERS: list[tuple[str, str, str]] = [
    ("research-ledger", "groups/*/projects/*/research/**", "safe"),
    ("costs", "groups/*/projects/*/config/costs_*.yaml", "review"),
    ("portfolio policy", "groups/*/projects/*/config/portfolio_policy.yaml", "review"),
    ("broker (kite)", "groups/*/projects/*/src/*/sources/kite.py", "review"),
    ("live market (nse_bse)", "groups/*/projects/*/src/*/sources/nse_bse.py", "review"),
    ("metric rules", "groups/*/projects/*/transform/seeds/*_map.csv", "review"),
    ("portfolio review", "groups/*/projects/*/src/*/portfolio/**", "review"),
    ("ingest (dlt)", "groups/*/projects/*/src/*/sources/**", "review"),
    ("strategies", "groups/*/projects/*/src/*/strategies/**", "review"),
    ("backtest engine", "groups/*/projects/*/src/*/backtest/**", "review"),
    ("research loop", "groups/*/projects/*/src/*/loop/**", "review"),
    ("data science", "groups/*/projects/*/src/*/science/**", "review"),
    ("semantic layer", "groups/*/projects/*/transform/models/semantic/**", "review"),
    ("dbt marts", "groups/*/projects/*/transform/models/marts/**", "review"),
    ("dbt intermediate", "groups/*/projects/*/transform/models/intermediate/**", "safe"),
    ("dbt staging", "groups/*/projects/*/transform/models/staging/**", "safe"),
    ("dbt (other)", "groups/*/projects/*/transform/**", "safe"),
    ("project tests", "groups/*/projects/*/tests/**", "safe"),
    ("decisions", "groups/*/projects/*/decisions/**", "safe"),
    ("knowledge graph", "groups/*/projects/*/kg/**", "safe"),
    ("project (other)", "groups/*/projects/*/**", "safe"),
    ("ontology", "groups/*/ontology/**", "review"),
    ("ontology bundle (okf)", "groups/*/okf/**", "safe"),
    ("group", "groups/**", "safe"),
    ("toolkit", "toolkit/**", "review"),
    ("ci / workflows", ".github/workflows/**", "review"),
    ("docs", "docs/**", "safe"),
    ("integration", "integration/**", "safe"),
    ("agent context", "CLAUDE.md", "safe"),
    ("agent context", "AGENTS.md", "safe"),
    ("agent context", "*.md", "safe"),
    ("agent tooling", ".claude/**", "safe"),
    ("agent tooling", ".agents/**", "safe"),
    ("agent tooling", ".mcp.json", "review"),
    ("agent tooling", ".gemini/**", "safe"),
    ("agent tooling", ".qwen/**", "safe"),
    ("agent tooling", ".cursor/**", "safe"),
    ("agent tooling", ".vscode/mcp.json", "safe"),
    ("governance", "gate.yaml", "review"),
    ("governance", "agents.yaml", "review"),
    ("vendor", "vendor.lock.json", "review"),
    ("vendor", "vendor/**", "review"),
    ("build", "*.toml", "review"),
    ("build", "uv.lock", "safe"),
    ("other", "**", "safe"),
]
SEV_ORDER = {"safe": 0, "review": 1, "breaking": 2}


@dataclass
class Report:
    base: str
    head_sha: str
    files: list[tuple[str, str]]
    layers: dict[str, list[str]] = field(default_factory=dict)
    layer_sev: dict[str, str] = field(default_factory=dict)
    gate: list[gate.Finding] = field(default_factory=list)
    conformance: dict[str, list] = field(default_factory=dict)
    agents: agents_sync.SyncResult | None = None
    kg_stale: list[str] = field(default_factory=list)
    okf_stale: list[str] = field(default_factory=list)
    projects: dict[str, dict] = field(default_factory=dict)
    ledger: list[dict] = field(default_factory=list)
    criteria_changed: bool = False
    new_adrs: list[str] = field(default_factory=list)
    vendor_pins: list[dict] = field(default_factory=list)
    vendor_drift: list[vendor.Drift] = field(default_factory=list)
    reasons: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    size: pr_stack.Size | None = None
    stack_plan: list[pr_stack.Stack] = field(default_factory=list)
    readiness: int = 0
    verdict: str = "clear"
    narrative: str = ""
    errors: list[str] = field(default_factory=list)


# --------------------------------------------------------------- analysis ----
def _layer_of(path: str) -> tuple[str, str]:
    for name, pat, sev in LAYERS:
        if paths.matches(path, pat):
            return name, sev
    return "other", "safe"


def _project_of(path: str) -> tuple[str, str] | None:
    parts = path.split("/")
    if len(parts) > 3 and parts[0] == "groups" and parts[2] == "projects":
        return parts[1], parts[3]
    return None


def _yml_names(text: str | None) -> set[str]:
    if not text:
        return set()
    try:
        doc = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return set()
    out = set()
    for key, prefix in (("models", "model:"), ("metrics", "metric:"), ("exposures", "exposure:"),
                        ("seeds", "seed:")):
        out |= {prefix + m["name"] for m in doc.get(key, []) or [] if isinstance(m, dict) and "name" in m}
    return out


def _seeds_for(path: str, graph: dict, base: str) -> set[str]:
    """Graph node ids a changed file stands for."""
    p = Path(path)
    ids = {n["id"] for n in graph["nodes"]}
    out: set[str] = set()
    strategies = {i for i in ids if i.startswith("strategy:")}
    if "/transform/models/" in path and p.suffix == ".sql":
        out.add(f"model:{p.stem}")
    elif "/transform/models/" in path and p.suffix == ".yml":
        head = (paths.root() / path).read_text(encoding="utf-8") if (paths.root() / path).exists() else None
        out |= _yml_names(head) | _yml_names(paths.show(base, path))
    elif "/transform/seeds/" in path:
        out.add(f"seed:{p.stem}")
    elif "/src/" in path and "/sources/" in path:
        out |= {n["id"] for n in graph["nodes"]
                if n["kind"] == "Table" and n["props"].get("dlt_source") == p.stem}
    elif "/src/" in path and any(f"/{d}/" in path for d in ("strategies", "backtest", "loop")):
        out |= strategies
    elif "/src/" in path and "/science/" in path:
        out |= {i for i in strategies if graph_node(graph, i)["props"].get("family") == "machine_learning"}
        out |= {"model:fct_model_forecasts_daily", "model:fct_market_regimes_daily"}
    elif "/config/costs_" in path:
        out |= strategies
    elif "/ontology/" in path:
        out |= {e["src"] for e in graph["edges"] if e["kind"] == "realises"}
    return out & ids


def graph_node(graph: dict, nid: str) -> dict:
    return next((n for n in graph["nodes"] if n["id"] == nid), {"props": {}})


def _graph_diff(base_g: dict, head_g: dict) -> dict:
    b = {n["id"]: n for n in base_g.get("nodes", [])}
    h = {n["id"]: n for n in head_g.get("nodes", [])}
    added = sorted(set(h) - set(b))
    removed = sorted(set(b) - set(h))
    changed = sorted(i for i in set(b) & set(h) if b[i] != h[i])
    return {"added": added, "removed": removed, "changed": changed,
            "added_by_kind": dict(Counter(h[i]["kind"] for i in added)),
            "removed_by_kind": dict(Counter(b[i]["kind"] for i in removed))}


def _ledger_delta(base: str) -> list[dict]:
    try:
        from trading_india.loop.ledger import Ledger  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        Ledger = None  # type: ignore[assignment]
    out = []
    for led in sorted(paths.root().glob("groups/*/projects/*/research/*/ledger.jsonl")):
        rel = paths.rel(led)
        head_lines = led.read_text(encoding="utf-8").splitlines()
        base_text = paths.show(base, rel) or ""
        base_lines = base_text.splitlines()
        new = [json.loads(x) for x in head_lines[len(base_lines):] if x.strip()]
        rewritten = head_lines[:len(base_lines)] != base_lines
        chain = "unknown"
        if Ledger is not None:
            problems = Ledger(path=led).verify()
            chain = "intact" if not problems else f"broken ({len(problems)})"
        out.append({"ledger": rel, "mode": led.parent.name, "records": len(head_lines),
                    "new_records": len(new),
                    "new_trials": sum(r.get("kind") == "trial" for r in new),
                    "new_verdicts": [{"strategy_id": r["strategy_id"], "outcome": r.get("outcome"),
                                      "failed_stage": r.get("failed_stage"), "reasons": r.get("reasons", [])}
                                     for r in new if r.get("kind") == "verdict"],
                    "history_rewritten": rewritten, "chain": chain})
    return out


def _vendor_pins(base: str) -> list[dict]:
    head = paths.root() / vendor.LOCK
    base_text = paths.show(base, vendor.LOCK)
    if not head.exists() or base_text is None:
        return []
    b = {u.name: u.commit for u in vendor.load(base_text)}
    out = []
    for u in vendor.load(head.read_text(encoding="utf-8")):
        if b.get(u.name) != u.commit:
            out.append({"name": u.name, "from": b.get(u.name), "to": u.commit})
    return out


def analyse(base: str, head: str = "HEAD", online: bool = False, parse: bool = True,
            narrate: bool = False) -> Report:
    files = paths.changed_files(base, head)
    head_sha = paths.git("rev-parse", head, check=False).strip() if head != "WORKTREE" else "worktree"
    r = Report(base=base, head_sha=head_sha, files=files)
    for _, f in files:
        layer, sev = _layer_of(f)
        r.layers.setdefault(layer, []).append(f)
        if SEV_ORDER[sev] > SEV_ORDER.get(r.layer_sev.get(layer, "safe"), 0) or layer not in r.layer_sev:
            r.layer_sev[layer] = sev
    # size (CLAUDE.md rule 9)
    r.size = pr_stack.count([f for _, f in files])
    if r.size.over:
        r.stack_plan = pr_stack.plan_files(r.size)
        r.reasons["breaking"].append(
            f"{len(r.size.counted)} files changed, over the {r.size.limit}-file limit (CLAUDE.md "
            f"rule 9): split into {len(r.stack_plan)} stacked PRs (`tst pr stack plan --base {base}`)")
    # gate
    r.gate = gate.check(base, head)
    for f in r.gate:
        if f.severity == "block":
            r.reasons["breaking"].append(f"gate: `{f.path}` — {f.message}")
        elif f.severity == "review":
            label = "maintainer path" if f.rule == "maintainer" else f"{f.rule.replace('_', '-')} path"
            r.reasons["review"].append(f"{label} `{f.path}` — {f.message}")
    # conformance
    for grp in paths.groups():
        r.conformance[grp] = validate(grp)
        errs = [i for i in r.conformance[grp] if i.severity == "error"]
        if errs:
            r.reasons["breaking"].append(f"ontology conformance: {len(errs)} error(s) in `{grp}`")
        r.okf_stale += okf.build(grp, check=True)
    if r.okf_stale:
        r.reasons["review"].append("OKF bundle is stale (`tst okf build`)")
    # agent context
    r.agents = agents_sync.sync(write=False, base=base)
    if not r.agents.clean:
        r.reasons["review"].append("agent context out of sync (`tst agents sync`); the sync job will fix it")
    if r.agents.skill_conflicts:
        r.reasons["breaking"].append("skill changed differently in two agent mirrors: "
                                     + ", ".join(r.agents.skill_conflicts))
    # knowledge graph + blast radius per project
    try:
        r.kg_stale = kg.build_all(parse=parse, check=True)
    except Exception as exc:  # noqa: BLE001
        r.errors.append(f"kg build: {exc}")
    if r.kg_stale:
        r.reasons["review"].append("knowledge graph is stale (`tst kg build`)")
    for grp in paths.groups():
        for proj in paths.projects(grp):
            try:
                head_g = kg.build_graph(grp, proj, parse=False)
            except Exception as exc:  # noqa: BLE001
                r.errors.append(f"{proj}: graph: {exc}")
                head_g = kg.load_graph(grp, proj)
            rel = paths.rel(paths.project_dir(grp, proj) / "kg" / "graph.json")
            base_text = paths.show(base, rel)
            base_g = kg.load_graph(grp, proj, base_text) if base_text else {"nodes": [], "edges": []}
            pfiles = [f for _, f in files if _project_of(f) == (grp, proj)]
            seeds: set[str] = set()
            for f in pfiles:
                seeds |= _seeds_for(f, head_g, base)
            reach = kg.downstream(head_g, seeds) | seeds
            kinds = defaultdict(list)
            for nid in sorted(reach):
                n = graph_node(head_g, nid)
                if n.get("kind") in ("Model", "Metric", "Exposure", "Strategy", "Test", "Table"):
                    kinds[n["kind"]].append(n.get("name", nid))
            owners = sorted({graph_node(head_g, i)["props"].get("owner") for i in reach
                             if i.startswith("exposure:")} - {None})
            diff = _graph_diff(base_g, head_g)
            removed_used = [i for i in diff["removed"]
                            if any(e["src"] == i for e in base_g.get("edges", []) if e["kind"] == "feeds")]
            if removed_used:
                r.reasons["breaking"].append(f"{proj}: removed node(s) that fed others: "
                                             + ", ".join(f"`{i}`" for i in removed_used[:6]))
            errs = sum(i.severity == "error" for i in r.conformance.get(grp, []))
            r.projects[f"{grp}/{proj}"] = {
                "files": len(pfiles), "seeds": sorted(seeds), "reach": {k: v for k, v in kinds.items()},
                "owners": owners, "graph_diff": diff, "conformance_errors": errs,
                "head_graph": head_g}
    # research
    r.ledger = _ledger_delta(base)
    for d in r.ledger:
        if d["history_rewritten"]:
            r.reasons["breaking"].append(f"`{d['ledger']}`: existing records were rewritten")
        if d["chain"].startswith("broken"):
            r.reasons["breaking"].append(f"`{d['ledger']}`: hash chain {d['chain']}")
    base_gate = yaml.safe_load(paths.show(base, "gate.yaml") or "{}") or {}
    head_gate = paths.load_yaml(paths.root() / "gate.yaml")
    r.criteria_changed = bool(base_gate) and base_gate.get("research") != head_gate.get("research")
    r.new_adrs = [f for s, f in files if s == "A" and "/decisions/ADR-" in f]
    if r.criteria_changed:
        where = "breaking" if not r.new_adrs else "review"
        r.reasons[where].append("acceptance criteria (`gate.yaml` research) changed"
                                + ("" if r.new_adrs else " without a new ADR — p-hacking risk; "
                                   "criteria apply to the next revision only"))
    if any(layer in r.layers for layer in ("strategies", "backtest engine", "costs")):
        r.reasons["review"].append("strategy, engine or cost code changed: past results are stale "
                                   "until the next research cycle re-runs them")
    # vendor
    r.vendor_pins = _vendor_pins(base)
    added_pins = [p["name"] for p in r.vendor_pins if not p["from"]]
    moved_pins = [p["name"] for p in r.vendor_pins if p["from"]]
    if added_pins:
        r.reasons["review"].append("upstream added: " + ", ".join(added_pins))
    if moved_pins:
        r.reasons["review"].append("vendor pin moved: " + ", ".join(moved_pins))
    try:
        r.vendor_drift = vendor.status(online=online)
    except Exception as exc:  # noqa: BLE001
        r.errors.append(f"vendor status: {exc}")
    for layer, sev in r.layer_sev.items():
        if sev == "review" and not any(layer in x for x in r.reasons["review"]):
            r.reasons["review"].append(f"{layer} touched")
    r.verdict = "block" if r.reasons["breaking"] else ("review" if r.reasons["review"] else "clear")
    r.readiness = readiness(r)
    if narrate:
        r.narrative = _narrate(r)
    return r


def readiness(r: Report) -> int:
    """0-100: how safe it is to let the research loop run on this tree unattended."""
    code_changed = any(f.endswith(".py") and "/tests/" not in f and "/research/" not in f for _, f in r.files)
    tests_changed = any("/tests/" in f or f.startswith("toolkit/tests/") for _, f in r.files)
    score = 0
    score += 25 if gate.verdict(r.gate) != "block" else 0
    score += 15 if r.agents and r.agents.clean else 0
    score += 15 if not any(i.severity == "error" for v in r.conformance.values() for i in v) else 0
    score += 10 if not r.kg_stale else 0
    score += 5 if not r.okf_stale else 0
    score += 15 if all(d["chain"] == "intact" and not d["history_rewritten"] for d in r.ledger) else 0
    score += 10 if (tests_changed or not code_changed) else 0
    score += 5 if not (r.criteria_changed and not r.new_adrs) else 0
    return score


# ---------------------------------------------------------------- rendering --
def _mid(s: str) -> str:
    return "n_" + "".join(c if c.isalnum() else "_" for c in s)


def mermaid(r: Report) -> str:
    lines = ["```mermaid", "flowchart LR", f'  PR["PR · {len(r.files)} file(s)"]:::pr']
    sev_cls = {"safe": "good", "review": "warning", "breaking": "critical"}
    for layer, files in sorted(r.layers.items()):
        sev = r.layer_sev.get(layer, "safe")
        lid = _mid("layer_" + layer)
        lines.append(f'  {lid}["{layer}<br/>{len(files)} file(s)"]:::{sev_cls[sev]}')
        lines.append(f"  PR --> {lid}")
    for key, p in sorted(r.projects.items()):
        if not p["files"]:
            continue
        pid = _mid("proj_" + key)
        lines.append(f'  subgraph {pid}["{key}"]')
        for kind, cls in (("Table", "node"), ("Model", "model"), ("Strategy", "strategy"),
                          ("Metric", "metric"), ("Exposure", "exposure")):
            names = p["reach"].get(kind, [])
            if not names:
                continue
            nid = _mid(f"{key}_{kind}")
            preview = ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
            lines.append(f'    {nid}["{kind} ×{len(names)}<br/><small>{preview}</small>"]:::{cls}')
        lines.append("  end")
        lines.append(f"  class {pid} grp")
        layer_ids = [_mid("layer_" + layer) for layer, files in r.layers.items()
                     if any(_project_of(f) and "/".join(_project_of(f)) == key for f in files)]
        chain = [_mid(f"{key}_{k}") for k in ("Table", "Model", "Strategy", "Metric", "Exposure")
                 if p["reach"].get(k)]
        if chain:
            for lid in layer_ids:
                lines.append(f"  {lid} --> {chain[0]}")
            for a, b in zip(chain, chain[1:], strict=False):
                lines.append(f"  {a} --> {b}")
    for pin in r.vendor_pins:
        vid = _mid("vendor_" + pin["name"])
        lines.append(f'  {vid}["{pin["name"]}<br/>{(pin["from"] or "new")[:8]} → {pin["to"][:8]}"]:::vendor')
        lines.append(f"  PR -.-> {vid}")
    if "toolkit" in r.layers:
        lines.append('  TK["tst toolkit<br/>every project"]:::platform')
        lines.append(f"  {_mid('layer_toolkit')} --> TK")
    lines.append(CLASSDEFS)
    lines.append("```")
    return "\n".join(lines)


def _icon(ok: bool) -> str:
    return "✅" if ok else "❌"


def markdown(r: Report) -> str:
    head = {"block": "🔴 BLOCK", "review": "🟡 REVIEW", "clear": "🟢 CLEAR"}[r.verdict]
    reach_tot = Counter()
    for p in r.projects.values():
        for k, v in p["reach"].items():
            reach_tot[k] += len(v)
    conf_ok = not any(i.severity == "error" for v in r.conformance.values() for i in v)
    out = [MARKER, f"## {head} — PR impact report", ""]
    out.append(f"> **{len(r.files)} file(s)** across **{len(r.layers)} layer(s)** · blast radius "
               f"**{reach_tot['Model']} model(s), {reach_tot['Metric']} metric(s), "
               f"{reach_tot['Exposure']} exposure(s), {reach_tot['Strategy']} strateg(y/ies)** · "
               f"conformance {_icon(conf_ok)} · agents in sync {_icon(bool(r.agents and r.agents.clean))} · "
               f"loop readiness **{r.readiness}/100**")
    out.append("")
    for sev, title in (("breaking", "Why it blocks"), ("review", "Why it needs review")):
        if r.reasons.get(sev):
            out.append(f"**{title}:**")
            out += [f"- {x}" for x in dict.fromkeys(r.reasons[sev])]
            out.append("")
    if r.narrative:
        out += ["> **Reviewer summary (Claude):** " + r.narrative.replace("\n", "\n> "), ""]
    out += [mermaid(r), ""]
    # layers
    out += ["### Layers touched", "", "| layer | files | severity |", "|---|---:|---|"]
    sev_badge = {"safe": "🟢 safe", "review": "🟡 review", "breaking": "🔴 breaking"}
    for layer, files in sorted(r.layers.items(), key=lambda kv: (-SEV_ORDER[r.layer_sev[kv[0]]], kv[0])):
        out.append(f"| {layer} | {len(files)} | {sev_badge[r.layer_sev[layer]]} |")
    out.append("")
    # size
    if r.size:
        out += ["### PR size", "",
                f"{_icon(not r.size.over)} {r.size.line()} (CLAUDE.md rule 9).", ""]
        if r.stack_plan:
            out += ["Split it into stacked PRs, each one logical unit "
                    f"(`uv run tst pr stack build --base {r.base} --prefix stack/<name>`):", "",
                    "<details><summary>Proposed stack</summary>", "",
                    pr_stack.plan_markdown(r.stack_plan, r.base, "this PR"), "</details>", ""]
    # projects
    touched = {k: p for k, p in r.projects.items() if p["files"]}
    if touched:
        out += ["### Projects touched", "",
                "| project | files | blast radius | exposure owners | conformance | ready |",
                "|---|---:|---|---|---|---|"]
        for key, p in sorted(touched.items()):
            br = ", ".join(f"{len(v)} {k.lower()}" for k, v in sorted(p["reach"].items())) or "—"
            ok = p["conformance_errors"] == 0
            out.append(f"| `{key}` | {p['files']} | {br} | {', '.join(p['owners']) or '—'} | "
                       f"{_icon(ok)} | {_icon(ok and r.verdict != 'block')} |")
        out.append("")
        for key, p in sorted(touched.items()):
            if not any(p["reach"].values()):
                continue
            out += [f"<details><summary>Blast radius — <code>{key}</code></summary>", ""]
            for kind, names in sorted(p["reach"].items()):
                shown = ", ".join(f"`{n}`" for n in names[:25])
                out.append(f"- **{kind}** ({len(names)}): {shown}{' …' if len(names) > 25 else ''}")
            d = p["graph_diff"]
            if d["added"] or d["removed"]:
                out.append(f"- **Graph diff:** +{len(d['added'])} / −{len(d['removed'])} node(s) "
                           f"(added {d['added_by_kind'] or '—'}, removed {d['removed_by_kind'] or '—'})")
            out += ["", "</details>", ""]
    if "toolkit" in r.layers:
        out += ["### ⚠️ Shared toolkit touched", "",
                "`toolkit/` is the platform layer of this repo (gate, sync, report, graph). A change "
                "here reaches every group and project; review it as platform code.", ""]
    # gate
    out += ["### Gate", ""]
    shown = [f for f in r.gate if f.severity != "info"]
    if shown:
        out += ["| path | rule | severity | why |", "|---|---|---|---|"]
        out += [f"| `{f.path}` | {f.rule} | {f.severity} | {f.message} |" for f in shown]
    else:
        out.append("No read-only, append-only, maintainer or secret path broken. ✅")
    info = [f for f in r.gate if f.severity == "info"]
    if info:
        out.append(f"\n<sub>{len(info)} generated / append-only file(s) changed as expected.</sub>")
    out.append("")
    # conformance
    issues = [(g, i) for g, v in r.conformance.items() for i in v]
    out += ["### Ontology conformance", ""]
    if issues:
        out += ["| group | severity | where | issue |", "|---|---|---|---|"]
        out += [f"| {g} | {i.severity} | `{i.where}` | {i.message} |" for g, i in issues[:40]]
    else:
        out.append("Every class, role, link and semantic measure resolves against the ontology. ✅")
    if r.okf_stale:
        out.append(f"\nOKF bundle stale: {', '.join(f'`{x}`' for x in r.okf_stale[:8])}")
    out.append("")
    # agents
    out += ["### Agent context (CLAUDE.md → every agent)", ""]
    a = r.agents
    if a and a.clean:
        out.append("All agent files and skill mirrors match CLAUDE.md. ✅")
    elif a:
        if a.hoisted:
            out.append(f"**{len(a.hoisted)} proposed rule(s)** will be hoisted into CLAUDE.md for every agent:")
            out += [f"- `{f}`: {rule}" for f, rule in a.hoisted]
        if a.stale:
            out.append("Stale: " + ", ".join(f"`{s}`" for s in a.stale))
        if a.skills_copied:
            out.append("Skills to mirror: " + ", ".join(f"`{s}`" for s in a.skills_copied))
        out.append("\nThe agent-sync job commits the regenerated files to this branch (or to main on merge).")
    out.append("")
    # research
    if r.ledger:
        out += ["### Research ledger", "", "| mode | records | new | new trials | new verdicts | chain |",
                "|---|---:|---:|---:|---|---|"]
        for d in r.ledger:
            verdicts = ", ".join(f"`{v['strategy_id']}` {v['outcome']}" for v in d["new_verdicts"]) or "—"
            chain = "✅ intact" if d["chain"] == "intact" else f"❌ {d['chain']}"
            if d["history_rewritten"]:
                chain += " · ❌ history rewritten"
            out.append(f"| {d['mode']} | {d['records']} | {d['new_records']} | {d['new_trials']} | "
                       f"{verdicts} | {chain} |")
        out.append("")
    if r.criteria_changed:
        out += ["**Acceptance criteria changed.** " + (
            f"Justified by {', '.join(f'`{x}`' for x in r.new_adrs)}; the new bar applies to the next "
            "revision of each strategy only." if r.new_adrs else
            "No new ADR in this PR. Changing the bar after seeing results is p-hacking."), ""]
    # vendor
    if r.vendor_drift or r.vendor_pins:
        out += ["### Vendored upstreams", "", vendor.table(r.vendor_drift) if r.vendor_drift else ""]
        if r.vendor_pins:
            out.append("\nPins added or moved in this PR: " + ", ".join(
                f"`{p['name']}` {(p['from'] or 'new')[:8]} → {p['to'][:8]}" for p in r.vendor_pins))
        out.append("")
    if r.errors:
        out += ["<details><summary>Report warnings</summary>", ""] + [f"- {e}" for e in r.errors] + ["", "</details>", ""]
    out.append(f"<sub>{len(r.files)} file(s) · loop readiness {r.readiness}/100 · {r.head_sha[:8]} · "
               f"generated by <code>tst pr report</code></sub>")
    return "\n".join(out) + "\n"


def as_json(r: Report) -> dict:
    return {
        "verdict": r.verdict, "readiness": r.readiness, "base": r.base, "head": r.head_sha,
        "files": [{"status": s, "path": f, "layer": _layer_of(f)[0]} for s, f in r.files],
        "layers": {k: {"files": len(v), "severity": r.layer_sev[k]} for k, v in r.layers.items()},
        "reasons": {k: list(dict.fromkeys(v)) for k, v in r.reasons.items()},
        "size": None if not r.size else {
            "limit": r.size.limit, "counted": len(r.size.counted),
            "regenerated": len(r.size.regenerated), "over": r.size.over,
            "stack": [{"index": s.index, "title": s.title, "files": s.files, "riding": s.riding}
                      for s in r.stack_plan]},
        "gate": [f.as_dict() for f in r.gate],
        "conformance": {g: [i.as_dict() for i in v] for g, v in r.conformance.items()},
        "agents": None if not r.agents else {
            "clean": r.agents.clean, "stale": r.agents.stale, "hoisted": r.agents.hoisted,
            "skills": r.agents.skills_copied, "conflicts": r.agents.skill_conflicts},
        "kg_stale": r.kg_stale, "okf_stale": r.okf_stale,
        "projects": {k: {kk: vv for kk, vv in p.items() if kk != "head_graph"} for k, p in r.projects.items()},
        "ledger": r.ledger, "criteria_changed": r.criteria_changed, "new_adrs": r.new_adrs,
        "vendor_pins": r.vendor_pins,
        "vendor_drift": [vars(d) for d in r.vendor_drift],
        "narrative": r.narrative, "errors": r.errors,
    }


# --------------------------------------------------------------- narrative --
def _narrate(r: Report) -> str:
    """Three sentences for the reviewer, from Claude. Optional; never decides the verdict."""
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return ""
    try:
        import anthropic  # noqa: PLC0415
    except ImportError:
        return ""
    facts = json.dumps({k: v for k, v in as_json(r).items() if k not in ("files", "conformance")},
                       default=str)[:60000]
    try:
        client = anthropic.Anthropic()
        msg = client.beta.messages.create(
            model="claude-opus-5-5",
            max_tokens=1200,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            system=("You summarise a computed PR impact report for a quant research repo. "
                    "Use only the facts given. Write at most three plain sentences: what the change "
                    "touches, what it reaches downstream, and the one thing a reviewer must check. "
                    "Never change or argue with the verdict."),
            messages=[{"role": "user", "content": f"Report facts (JSON):\n{facts}"}],
        )
    except Exception as exc:  # noqa: BLE001
        r.errors.append(f"narrative skipped: {type(exc).__name__}")
        return ""
    if msg.stop_reason == "refusal":
        return ""
    return " ".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()


def write(r: Report, out_md: str | None, out_json: str | None) -> str:
    md = markdown(r)
    if out_md:
        Path(out_md).write_text(md, encoding="utf-8")
    if out_json:
        Path(out_json).write_text(json.dumps(as_json(r), indent=2, default=str) + "\n", encoding="utf-8")
    return md
