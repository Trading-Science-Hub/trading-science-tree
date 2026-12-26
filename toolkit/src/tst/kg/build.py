"""The project knowledge graph: ontology, data lineage, semantic layer and research, as one graph.

Written to `groups/<g>/projects/<p>/kg/graph.json` in data-platform's shape
(`{"nodes": [{id, kind, name, layer, label, props}], "edges": [{src, dst, kind, props}]}`)
and its id scheme (`concept:`, `source:`, `table:<source>.<table>`, `col:table:…`,
`model:`, `col:model:<model>.<col>`, `metric:`, `dim:`, `exposure:`, `decision:`), plus
`kg/context_card.md` for agents and `groups/<g>/kg/group_card.md`. Inside data-platform,
`pf kg build` rebuilds the platform layers from the same sources; the research layer
below is this repo's addition.

Layers, each from its source of truth:

    ontology    groups/<g>/ontology            Concept, Property, Relation   (domain_of, range_of,
                                                                              has_property, subclass_of)
    ingest      contracts/annotations.yaml     Source, Table, Column         (contains, instantiates,
                                                                              has_column, links_to)
    transform   dbt manifest (dbt parse)       Model, Table(seed), Column,   (feeds, has_column,
                                               Test, Exposure                 tested_by, realises)
    semantic    dbt manifest semantic layer    Metric, Dimension             (measures, grouped_by, feeds)
    research    strategy registry + ledger     Strategy, StrategyCard,       (implements, reads,
                                               Evidence                       evidenced_by)
    governance  decisions/, gate.yaml, costs,  Decision, Policy, Upstream    (decides, governs, feeds)
                vendor.lock.json

The six kinds Strategy, StrategyCard and Upstream (nodes) and subclass_of,
implements and reads (edges) extend data-platform's vocabulary; `graph.json`
lists them under `schema.extensions`, and `tst export data-platform
--platform-kinds-only` folds them into platform kinds for a pf that rejects
unknown ones. Output is deterministic (sorted, no timestamps), so
`tst kg build --check` can gate CI.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from tst import paths
from tst.ontology.model import load as load_ontology

PLATFORM_NODE_KINDS = ["Column", "Test", "Exposure", "Metric", "Property", "Dimension", "Policy",
                       "Model", "Concept", "Relation", "Evidence", "Decision", "Table", "Source",
                       "Project"]
PLATFORM_EDGE_KINDS = ["has_column", "feeds", "tested_by", "has_property", "measures", "grouped_by",
                       "decides", "evidenced_by", "domain_of", "range_of", "governs", "contains",
                       "instantiates", "links_to", "realises"]
EXT_NODE_KINDS = {"Strategy": "Model", "StrategyCard": "Evidence", "Upstream": "Source"}
EXT_EDGE_KINDS = {"subclass_of": "instantiates", "implements": "realises", "reads": "feeds"}


@dataclass
class Graph:
    nodes: dict[str, dict] = field(default_factory=dict)
    edges: set[tuple[str, str, str, str]] = field(default_factory=set)  # src, dst, kind, props-json

    def node(self, nid: str, kind: str, name: str, layer: str, label: str = "", **props) -> str:
        clean = {k: v for k, v in props.items() if v not in (None, "", [], {})}
        if nid in self.nodes:
            self.nodes[nid]["props"].update(clean)
        else:
            self.nodes[nid] = {"id": nid, "kind": kind, "name": name, "layer": layer,
                               "label": label or name, "props": clean}
        return nid

    def edge(self, src: str, dst: str, kind: str, **props) -> None:
        if src in self.nodes and dst in self.nodes:
            self.edges.add((src, dst, kind, json.dumps(props, sort_keys=True) if props else ""))

    def as_json(self, meta: dict) -> dict:
        nodes = [dict(n, props=dict(sorted(n["props"].items()))) for _, n in sorted(self.nodes.items())]
        edges = [{"src": s, "dst": d, "kind": k, "props": json.loads(p) if p else {}}
                 for s, d, k, p in sorted(self.edges)]
        return {**meta, "nodes": nodes, "edges": edges}


# ----------------------------------------------------------------- layers ----
def add_ontology(g: Graph, group: str) -> None:
    o = load_ontology(group)
    for name, c in sorted(o.classes.items()):
        if c["tier"] == "platform" and name not in o.in_scope and not any(
                o.classes[x].get("parent") == name for x in o.group_classes()):
            continue
        g.node(f"concept:{name}", "Concept", name, "ontology", c.get("label", name),
               tier=c["tier"], parent=c.get("parent"), identity=c.get("identity"),
               description=" ".join(str(c.get("description", "")).split()))
        for pn, p in sorted((c.get("properties") or {}).items()):
            pid = g.node(f"property:{name}.{pn}", "Property", pn, "ontology", f"{name}.{pn}",
                         datatype=(p or {}).get("datatype"), role=(p or {}).get("role"),
                         required=bool((p or {}).get("required")))
            g.edge(f"concept:{name}", pid, "has_property")
    for name, c in o.classes.items():
        if c.get("parent"):
            g.edge(f"concept:{name}", f"concept:{c['parent']}", "subclass_of")
    for r in o.relations:
        rid = g.node(f"relation:{r['name']}", "Relation", r["name"], "ontology", r.get("label", r["name"]),
                     cardinality=r.get("cardinality"), inverse=r.get("inverse"),
                     description=" ".join(str(r.get("description", "")).split()))
        g.edge(f"concept:{r['domain']}", rid, "domain_of")
        g.edge(f"concept:{r['range']}", rid, "range_of")


def add_sources(g: Graph, pdir: Path, project_id: str) -> None:
    f = pdir / "contracts" / "annotations.yaml"
    if not f.exists():
        return
    data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    for r in sorted(data.get("resources", []), key=lambda r: (r.get("source", ""), r.get("resource", ""))):
        res = r.get("resource") or r.get("name")
        src = r.get("source", "raw")
        sid = g.node(f"source:{src}", "Source", src, "ingest", f"dlt source {src}", dlt_source=src)
        g.edge(project_id, sid, "contains")
        tid = g.node(f"table:{src}.{res}", "Table", res, "ingest", f"{src}.{res}",
                     concept=r.get("concept"), grain=r.get("grain"), dlt_source=src,
                     description=r.get("description"))
        g.edge(sid, tid, "contains")
        g.edge(tid, f"concept:{r.get('concept')}", "instantiates")
        for col, role in sorted((r.get("roles") or {}).items()):
            cid = g.node(f"col:table:{src}.{res}.{col}", "Column", col, "ingest", f"{res}.{col}",
                         role=role, table=f"{src}.{res}")
            g.edge(tid, cid, "has_column")
            tgt = (r.get("links") or {}).get(col)
            if tgt:
                g.edge(cid, f"concept:{tgt}", "links_to")


def _layer(path: str) -> str:
    parts = Path(path).parts
    for key in ("staging", "intermediate", "marts", "semantic", "utils"):
        if key in parts:
            return key
    return "transform"


def _manifest(pdir: Path, parse: bool) -> dict | None:
    tdir = pdir / "transform"
    mf = tdir / "target" / "manifest.json"
    if parse:
        dbt = Path(sys.executable).with_name("dbt")
        cmd = [str(dbt) if dbt.exists() else "dbt", "parse", "--project-dir", str(tdir),
               "--profiles-dir", str(tdir), "--quiet"]
        res = subprocess.run(cmd, capture_output=True, text=True, cwd=pdir)
        if res.returncode != 0:
            raise RuntimeError(f"dbt parse failed:\n{res.stdout[-2000:]}{res.stderr[-2000:]}")
    return json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else None


def add_dbt(g: Graph, m: dict, project_id: str) -> None:
    nodes = m.get("nodes", {})
    src_map = {}
    for uid, s in sorted(m.get("sources", {}).items()):
        # dbt source == dlt resource (same dataset.table): reuse the ingest Table node
        sid = g.node(f"source:{s['source_name']}", "Source", s["source_name"], "ingest",
                     f"dlt source {s['source_name']}", dlt_source=s["source_name"])
        g.edge(project_id, sid, "contains")
        nid = g.node(f"table:{s['source_name']}.{s['name']}", "Table", s["name"], "ingest",
                     f"{s['source_name']}.{s['name']}", dlt_source=s["source_name"],
                     concept=(s.get("meta") or {}).get("ontology_class"), dbt_unique_id=uid)
        g.edge(sid, nid, "contains")
        src_map[uid] = nid
    ids: dict[str, str] = dict(src_map)
    for uid, n in sorted(nodes.items()):
        rt = n["resource_type"]
        if rt == "model":
            nid = g.node(f"model:{n['name']}", "Model", n["name"], _layer(n["original_file_path"]),
                         materialized=n["config"].get("materialized"), tags=sorted(n.get("tags", [])),
                         path=n["original_file_path"], description=n.get("description", "")[:300],
                         ontology_class=(n.get("meta") or {}).get("ontology_class"),
                         ontology_exempt=(n.get("meta") or {}).get("ontology_exempt"))
            g.edge(project_id, nid, "contains")
            ids[uid] = nid
            cls = (n.get("meta") or {}).get("ontology_class")
            if cls:
                g.edge(nid, f"concept:{cls}", "realises")
            for cname, c in sorted(n.get("columns", {}).items()):
                meta = c.get("meta") or {}
                cid = g.node(f"col:model:{n['name']}.{cname}", "Column", cname,
                             _layer(n["original_file_path"]), f"{n['name']}.{cname}",
                             role=meta.get("role"), model=n["name"])
                g.edge(nid, cid, "has_column")
                if meta.get("links_to"):
                    g.edge(cid, f"concept:{meta['links_to']}", "links_to")
        elif rt == "seed":
            meta = n.get("meta") or {}
            ids[uid] = g.node(f"table:seed.{n['name']}", "Table", n["name"], "seed",
                              path=n["original_file_path"], concept=meta.get("ontology_class"),
                              ontology_exempt=meta.get("ontology_exempt"))
            g.edge(project_id, ids[uid], "contains")
            if meta.get("ontology_class"):
                g.edge(ids[uid], f"concept:{meta['ontology_class']}", "instantiates")
            for cname, c in sorted(n.get("columns", {}).items()):
                cmeta = c.get("meta") or {}
                cid = g.node(f"col:seed:{n['name']}.{cname}", "Column", cname, "seed",
                             f"{n['name']}.{cname}", role=cmeta.get("role"), seed=n["name"])
                g.edge(ids[uid], cid, "has_column")
                if cmeta.get("links_to"):
                    g.edge(cid, f"concept:{cmeta['links_to']}", "links_to")
    for uid, n in sorted(nodes.items()):
        if n["resource_type"] in ("model", "seed"):
            for dep in n.get("depends_on", {}).get("nodes", []):
                if dep in ids:
                    g.edge(ids[dep], ids[uid], "feeds")
        elif n["resource_type"] == "test":
            tm = n.get("test_metadata") or {}
            tid = g.node(f"test:{n['name']}", "Test", n["name"], "test",
                         test=tm.get("name") or "singular", column=n.get("column_name"),
                         tags=sorted(n.get("tags", [])))
            for dep in n.get("depends_on", {}).get("nodes", []):
                if dep in ids:
                    g.edge(ids[dep], tid, "tested_by")
    # semantic layer
    sem_model_to_model = {}
    for uid, sm in sorted(m.get("semantic_models", {}).items()):
        dep = next((d for d in sm.get("depends_on", {}).get("nodes", []) if d in ids), None)
        sem_model_to_model[uid] = ids.get(dep)
        for d in sm.get("dimensions", []):
            did = g.node(f"dim:{sm['name']}.{d['name']}", "Dimension", d["name"], "semantic",
                         f"{sm['name']}.{d['name']}", type=d.get("type"))
            if ids.get(dep):
                g.edge(ids[dep], did, "has_column")
    metric_ids = {uid: f"metric:{mt['name']}" for uid, mt in m.get("metrics", {}).items()}
    for uid, mt in sorted(m.get("metrics", {}).items()):
        meta = (mt.get("config") or {}).get("meta") or mt.get("meta") or {}
        g.node(metric_ids[uid], "Metric", mt["name"], "semantic", mt.get("label") or mt["name"],
               type=mt["type"], ratio_component=bool(meta.get("ratio_component")),
               description=(mt.get("description") or "")[:300])
    for uid, mt in sorted(m.get("metrics", {}).items()):
        for dep in mt.get("depends_on", {}).get("nodes", []):
            if dep in metric_ids:
                g.edge(metric_ids[dep], metric_ids[uid], "feeds")
            elif sem_model_to_model.get(dep):
                g.edge(metric_ids[uid], sem_model_to_model[dep], "measures")
                sm = m["semantic_models"][dep]
                for d in sm.get("dimensions", []):
                    g.edge(metric_ids[uid], f"dim:{sm['name']}.{d['name']}", "grouped_by")
    for _uid, e in sorted(m.get("exposures", {}).items()):
        xid = g.node(f"exposure:{e['name']}", "Exposure", e["name"], "exposure", e.get("label") or e["name"],
                     type=e.get("type"), owner=(e.get("owner") or {}).get("name"),
                     maturity=e.get("maturity"))
        for dep in e.get("depends_on", {}).get("nodes", []):
            if dep in ids:
                g.edge(ids[dep], xid, "feeds")
            elif dep in metric_ids:
                g.edge(metric_ids[dep], xid, "feeds")


def _ledger_outcomes(pdir: Path) -> dict[tuple[str, str], dict]:
    """(mode, strategy) -> latest verdict record, per committed research ledger."""
    out = {}
    rdir = pdir / "research"
    for led in sorted(rdir.glob("*/ledger.jsonl")) if rdir.exists() else []:
        mode = led.parent.name
        trials: Counter = Counter()
        for line in led.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("kind") == "trial":
                trials[r.get("strategy_id")] += 1
            if r.get("kind") == "verdict":
                out[(mode, r["strategy_id"])] = {**r, "_trials": trials[r.get("strategy_id")]}
    return out


def add_research(g: Graph, pdir: Path, project_id: str) -> None:
    try:
        sys.path.insert(0, str(pdir / "src"))
        from trading_india.strategies.library import REGISTRY  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - the research layer is optional
        return
    feature_model = "fct_feature_store_daily"
    for sid, s in sorted(REGISTRY.items()):
        nid = g.node(f"strategy:{sid}", "Strategy", sid, "research", s.title, family=s.family,
                     rebalance=s.rebalance, revision=s.revision, requires_fno=s.requires_fno,
                     hypothesis=s.hypothesis, reference=s.reference, spec_hash=s.spec_hash)
        g.edge(project_id, nid, "contains")
        g.edge(nid, "concept:Strategy", "instantiates")
        if s.card_id:
            cid = g.node(f"card:{s.card_id}", "StrategyCard", s.card_id, "research",
                         asset_class=s.card_id.split("/")[0], upstream="awesome-claude-trading")
            g.edge(nid, cid, "implements")
            g.edge("upstream:awesome-claude-trading", cid, "feeds")
        for feat in s.features:
            g.edge(nid, f"col:model:{feature_model}.{feat}", "reads")
    for (mode, sid), v in sorted(_ledger_outcomes(pdir).items()):
        eid = g.node(f"evidence:{mode}:{sid}:r{v.get('revision', 1)}", "Evidence", f"{sid} r{v.get('revision', 1)}",
                     "research", f"{sid} — {v.get('outcome')} ({mode})", data_mode=mode,
                     outcome=v.get("outcome"), failed_at=v.get("failed_stage"),
                     reasons=v.get("reasons"), trials=v["_trials"], record_hash=v.get("hash", "")[:16])
        g.edge(f"strategy:{sid}", eid, "evidenced_by")


ADR_TITLE = re.compile(r"^#\s+(.+)$", re.M)
ADR_STATUS = re.compile(r"^\*{0,2}Status\*{0,2}:?\*{0,2}\s*(\w+)", re.M | re.I)
TICKED = re.compile(r"`([A-Za-z_][\w./-]*)`")


def add_governance(g: Graph, pdir: Path, project_id: str) -> None:
    root = paths.root()
    for adr in sorted((pdir / "decisions").glob("ADR-*.md")) if (pdir / "decisions").exists() else []:
        text = adr.read_text(encoding="utf-8")
        t = ADR_TITLE.search(text)
        st = ADR_STATUS.search(text)
        did = g.node(f"decision:{adr.stem.split('-', 2)[0]}-{adr.stem.split('-', 2)[1]}", "Decision", adr.stem,
                     "governance", t.group(1).strip() if t else adr.stem,
                     status=st.group(1).lower() if st else None, path=paths.rel(adr))
        g.edge(project_id, did, "contains")
        for name in sorted(set(TICKED.findall(text))):
            for prefix in ("model:", "strategy:", "concept:", "metric:", "source:", "table:market_data.",
                           "policy:", "upstream:"):
                if f"{prefix}{name}" in g.nodes:
                    g.edge(did, f"{prefix}{name}", "decides")
    gate = paths.load_yaml(root / "gate.yaml")
    if gate.get("research"):
        pid = g.node("policy:research_criteria", "Policy", "research_criteria", "governance",
                     "Pre-registered acceptance criteria (gate.yaml research)",
                     criteria_sha=_sha(json.dumps(gate["research"], sort_keys=True)))
        g.edge(pid, "concept:BacktestTrial", "governs")
        g.edge(pid, "concept:Strategy", "governs")
    for cfg in sorted((pdir / "config").glob("costs_*.yaml")) if (pdir / "config").exists() else []:
        c = paths.load_yaml(cfg)
        pid = g.node(f"policy:{cfg.stem}", "Policy", cfg.stem, "governance", f"Transaction costs ({cfg.stem})",
                     as_of=str(c.get("as_of")), verify_before_live=c.get("verify_before_live"),
                     path=paths.rel(cfg))
        g.edge(pid, "concept:Strategy", "governs")
    lock = root / "vendor.lock.json"
    if lock.exists():
        for u in json.loads(lock.read_text(encoding="utf-8"))["upstreams"]:
            g.node(f"upstream:{u['name']}", "Upstream", u["name"], "governance", u["name"],
                   url=u["url"], commit=u["commit"], license=u.get("license"), role=u.get("role"))


def _sha(s: str) -> str:
    import hashlib  # noqa: PLC0415
    return hashlib.sha256(s.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ cards ----
def context_card(data: dict, group: str, project: str) -> str:
    nodes = data["nodes"]
    by_kind = Counter(n["kind"] for n in nodes)
    edges = Counter(e["kind"] for e in data["edges"])
    marts = sorted((n for n in nodes if n["kind"] == "Model" and n["layer"] == "marts"), key=lambda n: n["name"])
    metrics = sorted(n["name"] for n in nodes if n["kind"] == "Metric" and not n["props"].get("ratio_component"))
    strat = sorted((n for n in nodes if n["kind"] == "Strategy"), key=lambda n: n["name"])
    ev = defaultdict(list)
    for e in data["edges"]:
        if e["kind"] == "evidenced_by":
            ev[e["src"]].append(next(n for n in nodes if n["id"] == e["dst"]))
    lines = [f"## {project} — knowledge-graph card", "",
             "Generated by `tst kg build` from the ontology, dlt contracts, dbt manifest, strategy "
             "registry, research ledger and decisions. Query it with `tst kg query <name>`; never "
             "read the graph file whole.", "",
             "**Nodes:** " + ", ".join(f"{k} {v}" for k, v in sorted(by_kind.items())),
             "**Edges:** " + ", ".join(f"{k} {v}" for k, v in sorted(edges.items())), "",
             "### Marts → concept", ""]
    lines += [f"- `{n['name']}` → {n['props'].get('ontology_class') or '—'}" for n in marts]
    lines += ["", "### Metrics (answers; ratio components hidden)", "", ", ".join(f"`{m}`" for m in metrics) or "—",
              "", "### Strategies", "", "| strategy | family | rebalance | card | latest evidence |",
              "|---|---|---|---|---|"]
    card_of = {e["src"]: e["dst"].removeprefix("card:") for e in data["edges"] if e["kind"] == "implements"}
    for s in strat:
        evs = "; ".join(f"{x['props'].get('outcome')} ({x['props'].get('data_mode')}"
                        + (f", failed {x['props'].get('failed_at')}" if x['props'].get('failed_at') else "") + ")"
                        for x in ev.get(s["id"], [])) or "not yet tested"
        lines.append(f"| `{s['name']}` | {s['props'].get('family')} | {s['props'].get('rebalance')} | "
                     f"{card_of.get(s['id'], '—')} | {evs} |")
    lines += ["", f"Group rules: `groups/{group}/CLAUDE.md`. Ontology: `groups/{group}/okf/index.md`."]
    return "\n".join(lines) + "\n"


def group_card(group: str) -> str:
    o = load_ontology(group)
    projs = paths.projects(group)
    return (f"## {group} — group index\n\n**Projects ({len(projs)}):** "
            + ", ".join(f"`{p}`" for p in projs)
            + f"\n**Ontology classes in scope:** {', '.join(o.in_scope)}"
            + f"\n**Group classes ({len(o.group_classes())}):** {', '.join(o.group_classes())}\n\n"
            "Each project is one market with its own warehouse, calendar and cost schedule; they "
            "share this ontology and the group rules. **Do not read a sister project's files from "
            "another project.** Cross-market questions belong to a `<group>-rollup` project that "
            "attaches sister warehouses READ_ONLY.\n")


# ------------------------------------------------------------------- main ----
def build_graph(group: str, project: str, parse: bool = True) -> dict:
    pdir = paths.project_dir(group, project)
    g = Graph()
    project_id = g.node(f"project:{project}", "Project", project, "project", group=group)
    add_ontology(g, group)
    add_governance(g, pdir, project_id)   # upstream + policy nodes first, so research can link
    add_sources(g, pdir, project_id)
    m = _manifest(pdir, parse)
    if m:
        add_dbt(g, m, project_id)
    add_research(g, pdir, project_id)
    add_governance(g, pdir, project_id)   # second pass: ADRs can now name models and strategies
    meta = {"version": 1, "group": group, "project": project,
            "schema": {"node_kinds": PLATFORM_NODE_KINDS, "edge_kinds": PLATFORM_EDGE_KINDS,
                       "extensions": {"node_kinds": EXT_NODE_KINDS, "edge_kinds": EXT_EDGE_KINDS}},
            "sources": {"dbt_manifest": bool(m)}}
    return g.as_json(meta)


def build_project(group: str, project: str, parse: bool = True, check: bool = False) -> list[str]:
    """Write graph.json + context_card.md (+ the group card). Returns the files that differed."""
    pdir = paths.project_dir(group, project)
    data = build_graph(group, project, parse)
    outputs = {
        pdir / "kg" / "graph.json": json.dumps(data, indent=1, sort_keys=False) + "\n",
        pdir / "kg" / "context_card.md": context_card(data, group, project),
        paths.group_dir(group) / "kg" / "group_card.md": group_card(group),
    }
    stale = []
    for f, text in outputs.items():
        if not f.exists() or f.read_text(encoding="utf-8") != text:
            stale.append(paths.rel(f) if f.exists() else str(f.relative_to(paths.root())))
            if not check:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text, encoding="utf-8")
    return stale


def build_all(parse: bool = True, check: bool = False) -> list[str]:
    out = []
    for grp in paths.groups():
        for p in paths.projects(grp):
            out += build_project(grp, p, parse=parse, check=check)
    return out


def load_graph(group: str, project: str, text: str | None = None) -> dict:
    if text is not None:
        return json.loads(text)
    f = paths.project_dir(group, project) / "kg" / "graph.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"nodes": [], "edges": []}


def neighbours(data: dict, query: str, depth: int = 1) -> dict:
    """Nodes whose id or name matches `query`, with their neighbourhood to `depth` hops."""
    q = query.lower()
    seeds = {n["id"] for n in data["nodes"] if q == n["name"].lower() or q == n["id"].lower()}
    seeds = seeds or {n["id"] for n in data["nodes"] if q in n["id"].lower()}
    keep, frontier = set(seeds), set(seeds)
    adj = defaultdict(set)
    for e in data["edges"]:
        adj[e["src"]].add(e["dst"])
        adj[e["dst"]].add(e["src"])
    for _ in range(depth):
        frontier = {m for n in frontier for m in adj[n]} - keep
        keep |= frontier
    return {"seeds": sorted(seeds),
            "nodes": [n for n in data["nodes"] if n["id"] in keep],
            "edges": [e for e in data["edges"] if e["src"] in keep and e["dst"] in keep]}


def downstream(data: dict, starts: set[str], kinds: tuple[str, ...] = ("feeds", "tested_by", "reads")) -> set[str]:
    """Everything reachable from `starts` along lineage edges (`reads` is walked in reverse:
    a strategy that reads a column is downstream of it)."""
    fwd = defaultdict(set)
    for e in data["edges"]:
        if e["kind"] in kinds:
            if e["kind"] == "reads":
                fwd[e["dst"]].add(e["src"])
            else:
                fwd[e["src"]].add(e["dst"])
    # a model's columns are part of it: column -> strategy via reads
    for e in data["edges"]:
        if e["kind"] == "has_column":
            fwd[e["src"]].add(e["dst"])
    seen, stack = set(), list(starts)
    while stack:
        n = stack.pop()
        for m in fwd[n]:
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return seen
