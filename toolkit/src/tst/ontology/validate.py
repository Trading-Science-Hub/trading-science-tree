"""Conformance: every class, role and link the code names must exist in the ontology.

Checked, per group:

1. instance.yaml   names platform classes only
2. extension.yaml  parents resolve, identity is a property, roles exist, datatypes agree,
                   relation domain/range resolve, relation names are unique
3. dlt contracts   each project's contracts/annotations.yaml (exported by the ingest
                   stage from the @annotate registry): the concept is concrete, roles and
                   link targets exist, every link is an edge of the topology, money has a
                   currency, and a resource annotates exactly one key column
4. dbt yml         `meta.ontology_class`, column `meta.role` and `meta.links_to`; every
                   metric has a `label` (dbt 1.11 refuses a metric without one)
5. semantic layer  a `sum` measure over a non-additive role (unit_price, ratio_statistic,
                   probability, rate_fraction) is allowed only behind a simple metric
                   flagged `ratio_component` — the building block of a mean, never an answer

6. lineage         the chain over each project's committed knowledge graph: every dlt
                   table and every model and seed carries a concept, the class changes
                   between parent and child only along a relation, and the metrics,
                   exposures and strategies read classed models (tst.kg.lineage)

Rules 3 and 4 copy data-platform's `pf check` (pf.ontology.validate) so they fail here,
offline, before `tst platform check` runs them at the pin. When the two disagree,
`pf check` is right and this module is brought into line (docs/platform.md).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from tst import paths
from tst.ontology.model import NON_ADDITIVE, Ontology, load

IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
CURRENCY = re.compile(r"^[A-Z]{3}$")
KEY_ROLES = ("natural_key", "surrogate_key")


@dataclass(frozen=True)
class Issue:
    severity: str   # error | warning
    where: str
    message: str

    def as_dict(self) -> dict:
        return asdict(self)


def _yml_files(d: Path) -> list[Path]:
    return sorted(p for p in d.rglob("*.yml") if "target" not in p.parts and "dbt_packages" not in p.parts)


def check_ontology(o: Ontology) -> list[Issue]:
    out: list[Issue] = []
    where = f"groups/{o.group}/ontology"
    for c in o.in_scope:
        if o.classes.get(c, {}).get("tier") != "platform":
            out.append(Issue("error", f"{where}/instance.yaml", f"class {c!r} is not a platform class"))
    for name in o.group_classes():
        spec = o.classes[name]
        parent = spec.get("parent")
        if parent and parent not in o.classes:
            out.append(Issue("error", f"{where}/extension.yaml", f"{name}: parent {parent!r} is undefined"))
        if parent and o.classes.get(parent, {}).get("tier") == "platform" and parent not in o.in_scope:
            out.append(Issue("warning", f"{where}/instance.yaml",
                             f"{name} extends platform class {parent!r}, which instance.yaml does not list"))
        props = spec.get("properties") or {}
        ident = spec.get("identity")
        if ident and ident not in props:
            out.append(Issue("error", f"{where}/extension.yaml", f"{name}: identity {ident!r} is not a property"))
        for pname, p in props.items():
            role = (p or {}).get("role")
            if role and role not in o.roles:
                out.append(Issue("error", f"{where}/extension.yaml", f"{name}.{pname}: role {role!r} is undefined"))
            elif role:
                want, have = o.roles[role].get("datatype"), (p or {}).get("datatype")
                compatible = {("decimal", "integer"), ("decimal", "double"),
                              ("timestamp", "date")}   # a session date is a day-grain event time
                if want and have and want != have and (want, have) not in compatible:
                    out.append(Issue("warning", f"{where}/extension.yaml",
                                     f"{name}.{pname}: datatype {have} but role {role} is {want}"))
    names = set()
    for r in o.relations:
        n = r.get("name", "?")
        if n in names:
            out.append(Issue("error", f"{where}/extension.yaml", f"relation {n!r} declared twice"))
        names.add(n)
        for end in ("domain", "range"):
            if r.get(end) not in o.classes:
                out.append(Issue("error", f"{where}/extension.yaml", f"relation {n}: {end} {r.get(end)!r} is undefined"))
    return out


def check_annotations(o: Ontology, project_dir: Path) -> list[Issue]:
    f = project_dir / "contracts" / "annotations.yaml"
    if not f.exists():
        return [Issue("warning", paths.rel(f), "missing — run the ingest stage to export it")]
    data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    out = []
    for r in data.get("resources", []):
        res = r.get("resource") or r.get("name")
        where = f"{paths.rel(f)}#{res}"
        concept = r.get("concept")
        roles = r.get("roles") or {}
        if concept not in o.classes:
            out.append(Issue("error", where, f"concept {concept!r} is undefined"))
        elif o.classes[concept].get("abstract"):
            out.append(Issue("error", where, f"concept {concept!r} is abstract; use a concrete subclass"))
        for col, role in roles.items():
            if role not in o.roles:
                out.append(Issue("error", where, f"{col}: role {role!r} is undefined"))
        for col, target in (r.get("links") or {}).items():
            if target not in o.classes:
                out.append(Issue("error", where, f"{col}: links to undefined class {target!r}"))
            elif concept in o.classes and not o.edge_allowed(concept, target):
                out.append(Issue("error", where, f"{col}: the topology has no edge between "
                                                 f"{concept!r} and {target!r}; add a relation"))
        money = [c for c, role in roles.items() if role == "money_amount"]
        if money and "currency_code" not in roles.values() and not r.get("currency"):
            out.append(Issue("error", where, f"{', '.join(money)}: money_amount with no currency_code "
                                             "column and no constant currency"))
        if r.get("currency") and not CURRENCY.match(str(r["currency"])):
            out.append(Issue("error", where, f"currency {r['currency']!r} is not an ISO 4217 code"))
        keys = [c for c, role in roles.items() if role in KEY_ROLES]
        if not keys:
            out.append(Issue("warning", where, "no natural_key or surrogate_key column"))
        elif len(keys) > 1:
            out.append(Issue("warning", where, f"key columns {', '.join(keys)}: annotate one key and "
                                               "declare a compound key in the resource primary_key"))
    return out


def _models_meta(project_dir: Path) -> tuple[dict[str, dict[str, str]], list[tuple[Path, dict]], list[tuple[Path, dict]]]:
    """(column roles per model, model entries, semantic files)."""
    roles: dict[str, dict[str, str]] = {}
    models, sem = [], []
    for y in _yml_files(project_dir / "transform" / "models"):
        doc = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
        for m in doc.get("models", []) or []:
            models.append((y, m))
            roles[m["name"]] = {c["name"]: ((c.get("meta") or {}).get("role") or "")
                                for c in m.get("columns", []) or [] if isinstance(c, dict)}
        if doc.get("semantic_models") or doc.get("metrics"):
            sem.append((y, doc))
    return roles, models, sem


def check_dbt(o: Ontology, project_dir: Path) -> list[Issue]:
    out = []
    col_roles, models, sem = _models_meta(project_dir)
    for y, m in models:
        where = f"{paths.rel(y)}#{m['name']}"
        cls = (m.get("meta") or {}).get("ontology_class")
        if cls and cls not in o.classes:
            out.append(Issue("error", where, f"ontology_class {cls!r} is undefined"))
        for c in m.get("columns", []) or []:
            meta = (c.get("meta") or {}) if isinstance(c, dict) else {}
            if meta.get("role") and meta["role"] not in o.roles:
                out.append(Issue("error", where, f"{c['name']}: role {meta['role']!r} is undefined"))
            if meta.get("links_to") and meta["links_to"] not in o.classes:
                out.append(Issue("error", where, f"{c['name']}: links_to {meta['links_to']!r} is undefined"))
    # semantic additivity
    ratio_components: set[str] = set()
    simple_of: dict[str, list[str]] = {}
    for _, doc in sem:
        for met in doc.get("metrics", []) or []:
            if met.get("type") == "simple":
                measure = (met.get("type_params") or {}).get("measure")
                measure = measure.get("name") if isinstance(measure, dict) else measure
                simple_of.setdefault(measure, []).append(met["name"])
                if ((met.get("config") or {}).get("meta") or {}).get("ratio_component"):
                    ratio_components.add(met["name"])
    for y, doc in sem:
        for met in doc.get("metrics", []) or []:
            if not met.get("label"):
                out.append(Issue("error", f"{paths.rel(y)}#{met['name']}", "metric has no label"))
        for sm in doc.get("semantic_models", []) or []:
            ref = re.search(r"ref\(['\"]([^'\"]+)['\"]\)", sm.get("model", ""))
            model = ref.group(1) if ref else ""
            for ms in sm.get("measures", []) or []:
                expr = str(ms.get("expr") or ms["name"]).strip()
                role = col_roles.get(model, {}).get(expr, "") if IDENT.match(expr) else ""
                if ms.get("agg") == "sum" and role in NON_ADDITIVE:
                    exposed = [m for m in simple_of.get(ms["name"], []) if m not in ratio_components]
                    if exposed:
                        out.append(Issue("error", f"{paths.rel(y)}#{sm['name']}.{ms['name']}",
                                         f"sum over {model}.{expr} (role {role}, not additive) is exposed "
                                         f"as metric(s) {', '.join(exposed)}; flag them ratio_component "
                                         "or use a ratio/average"))
    return out


def check_lineage(o: Ontology, project_dir: Path) -> list[Issue]:
    from tst.kg import lineage  # noqa: PLC0415

    graph = project_dir / "kg" / "graph.json"
    if not graph.exists():
        return [Issue("warning", paths.rel(graph), "missing — run `tst kg build`")]
    return [Issue("error", f"{paths.rel(graph)}#{b.node}", f"lineage ({b.rule}): {b.message}")
            for b in lineage.check_file(graph, o)]


def validate(group: str) -> list[Issue]:
    o = load(group)
    issues = check_ontology(o)
    for p in paths.projects(group):
        d = paths.project_dir(group, p)
        issues += check_annotations(o, d)
        issues += check_dbt(o, d)
        issues += check_lineage(o, d)
    return issues


def validate_all() -> dict[str, list[Issue]]:
    return {g: validate(g) for g in paths.groups()}
