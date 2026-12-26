"""The ontology chain, from dlt extraction to the last answer, with no break.

Reads a project's knowledge graph (`kg/graph.json`, kept current by `tst kg build
--check`) and the group ontology. Five rules, in the order the data moves:

1. extracted   every dlt table instantiates a concept, and a model reads it. A table
               nothing models is a chain that stops at raw.
2. carried     every model and seed carries a concept, or states why it carries none
               in `meta.ontology_exempt` (a MetricFlow time spine, a mapping rule).
3. rooted      every model with a concept reaches a dlt table or a seed upstream.
4. continuous  a model's concept is the concept of one of its parents, or joined to
               one of theirs by a relation of the topology. The class never changes
               without an edge that says how the two are related.
5. delivered   every metric measures, every exposure reads and every strategy reads a
               model that carries a concept: the ontology reaches the answers.

`tst ontology validate` runs these over the committed graph of every project.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from tst.ontology.model import Ontology


@dataclass(frozen=True)
class Break:
    rule: str
    node: str
    message: str


class _Graph:
    def __init__(self, data: dict):
        self.nodes = {n["id"]: n for n in data.get("nodes", [])}
        self.out: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.inn: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for e in data.get("edges", []):
            self.out[e["src"]].append((e["kind"], e["dst"]))
            self.inn[e["dst"]].append((e["kind"], e["src"]))

    def kind(self, nid: str) -> str:
        return self.nodes.get(nid, {}).get("kind", "")

    def of(self, kind: str) -> list[dict]:
        return sorted((n for n in self.nodes.values() if n["kind"] == kind), key=lambda n: n["id"])

    def concept(self, nid: str) -> str | None:
        for k, dst in self.out[nid]:
            if k in ("realises", "instantiates") and dst.startswith("concept:"):
                return dst.removeprefix("concept:")
        return None

    def exempt(self, nid: str) -> str:
        return str((self.nodes.get(nid, {}).get("props") or {}).get("ontology_exempt") or "")

    def parents(self, nid: str) -> list[str]:
        return [s for k, s in self.inn[nid] if k == "feeds" and self.kind(s) in ("Model", "Table")]


def _is_dlt(g: _Graph, nid: str) -> bool:
    n = g.nodes.get(nid, {})
    return n.get("kind") == "Table" and n.get("layer") == "ingest"


def _is_seed(g: _Graph, nid: str) -> bool:
    n = g.nodes.get(nid, {})
    return n.get("kind") == "Table" and n.get("layer") == "seed"


def _rooted(g: _Graph, nid: str) -> bool:
    seen, todo = set(), [nid]
    while todo:
        cur = todo.pop()
        if cur in seen:
            continue
        seen.add(cur)
        if _is_dlt(g, cur) or _is_seed(g, cur):
            return True
        todo += g.parents(cur)
    return False


def _related(o: Ontology, a: str, b: str) -> bool:
    return o.is_a(a, b) or o.is_a(b, a) or o.edge_allowed(a, b)


def _measured_models(g: _Graph, metric: str) -> set[str]:
    """The models a metric measures, through the metrics it is built from."""
    out, seen, todo = set(), set(), [metric]
    while todo:
        cur = todo.pop()
        if cur in seen:
            continue
        seen.add(cur)
        out |= {d for k, d in g.out[cur] if k == "measures"}
        todo += [s for k, s in g.inn[cur] if k == "feeds" and g.kind(s) == "Metric"]
    return out


def check(data: dict, o: Ontology) -> list[Break]:
    g = _Graph(data)
    out: list[Break] = []

    for t in g.of("Table"):
        if not _is_dlt(g, t["id"]):
            continue
        if not g.concept(t["id"]):
            out.append(Break("extracted", t["id"], "dlt table instantiates no concept"))
        if not any(k == "feeds" and g.kind(d) == "Model" for k, d in g.out[t["id"]]):
            out.append(Break("extracted", t["id"], "no model reads this dlt table: the chain stops at raw"))

    carried = [n for n in g.of("Model")] + [t for t in g.of("Table") if _is_seed(g, t["id"])]
    for n in carried:
        if not g.concept(n["id"]) and not g.exempt(n["id"]):
            out.append(Break("carried", n["id"], "carries no concept: set meta.ontology_class, or "
                                                 "meta.ontology_exempt with the reason"))

    for m in g.of("Model"):
        cls = g.concept(m["id"])
        if not cls:
            continue
        if not _rooted(g, m["id"]):
            out.append(Break("rooted", m["id"], "reaches no dlt table or seed upstream"))
        ups = [(p, g.concept(p)) for p in g.parents(m["id"]) if not g.exempt(p)]
        ups = [(p, c) for p, c in ups if c]
        if ups and not any(_related(o, cls, c) for _, c in ups):
            names = ", ".join(sorted(f"{g.nodes[p]['name']} ({c})" for p, c in ups))
            out.append(Break("continuous", m["id"], f"{cls} is neither the concept of, nor related "
                                                    f"by the topology to, any parent: {names}"))

    classed = {m["id"] for m in g.of("Model") if g.concept(m["id"])}
    for met in g.of("Metric"):
        if not (_measured_models(g, met["id"]) & classed):
            out.append(Break("delivered", met["id"], "measures no model that carries a concept"))
    for ex in g.of("Exposure"):
        ups = [s for k, s in g.inn[ex["id"]] if k == "feeds"]
        bare = sorted(g.nodes[s]["name"] for s in ups if g.kind(s) == "Model" and s not in classed)
        if not ups:
            out.append(Break("delivered", ex["id"], "the exposure reads no model"))
        elif bare:
            out.append(Break("delivered", ex["id"], f"reads models with no concept: {', '.join(bare)}"))
    for s in g.of("Strategy"):
        cols = [d for k, d in g.out[s["id"]] if k == "reads"]
        models = {src for c in cols for k, src in g.inn[c] if k == "has_column"}
        if cols and not models & classed:
            out.append(Break("delivered", s["id"], "reads no column of a model that carries a concept"))
    return out


def check_file(graph: Path, o: Ontology) -> list[Break]:
    import json

    return check(json.loads(graph.read_text(encoding="utf-8")), o)
