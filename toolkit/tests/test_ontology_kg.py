from pathlib import Path

from tst import paths
from tst.kg import build as kg
from tst.ontology import model, okf, validate


def test_repo_ontology_is_conformant():
    errors = [i for i in validate.validate("trading") if i.severity == "error"]
    assert errors == []


def test_undefined_role_and_parent_are_errors():
    o = model.load("trading")
    o.classes["Bogus"] = {"tier": "group", "parent": "Nope", "identity": "k",
                          "properties": {"k": {"datatype": "string", "role": "made_up"}}}
    msgs = [i.message for i in validate.check_ontology(o) if i.severity == "error"]
    assert any("parent 'Nope'" in m for m in msgs)
    assert any("role 'made_up'" in m for m in msgs)


def test_exposed_sum_over_a_non_additive_role_is_an_error(tmp_path, monkeypatch):
    proj = tmp_path / "p"
    models = proj / "transform" / "models"
    models.mkdir(parents=True)
    (models / "m.yml").write_text(
        "models:\n  - name: fct_x\n    columns:\n      - {name: sharpe, meta: {role: ratio_statistic}}\n")
    sem = models / "s.yml"
    sem.write_text(
        "semantic_models:\n  - name: x\n    model: ref('fct_x')\n"
        "    measures:\n      - {name: sharpe_sum, agg: sum, expr: sharpe}\n"
        "metrics:\n  - name: sharpe_sum\n    type: simple\n    type_params: {measure: sharpe_sum}\n")
    monkeypatch.setattr(paths, "rel", lambda p: str(p))   # temp files live outside the repo
    o = model.load("trading")
    assert any("not additive" in i.message for i in validate.check_dbt(o, proj))
    sem.write_text(sem.read_text().replace(
        "type_params: {measure: sharpe_sum}",
        "type_params: {measure: sharpe_sum}\n    config: {meta: {ratio_component: true}}"))
    assert not any("not additive" in i.message for i in validate.check_dbt(o, proj))


def _contract(tmp_path, resource: str) -> Path:
    proj = tmp_path / "p"
    (proj / "contracts").mkdir(parents=True)
    (proj / "contracts" / "annotations.yaml").write_text("resources:\n" + resource)
    return proj


def test_contract_rules_match_pf_check(tmp_path, monkeypatch):
    """The four rules data-platform's `pf check` added over the vocabulary checks."""
    monkeypatch.setattr(paths, "rel", lambda p: str(p))
    o = model.load("trading")
    proj = _contract(tmp_path, (
        "- resource: kite_positions\n  concept: Position\n"
        "  roles: {position_id: natural_key, tradingsymbol: foreign_key, pnl: money_amount}\n"
        "  links: {tradingsymbol: Instrument}\n  currency: INR\n"
        "- resource: bad\n  concept: Position\n"
        "  roles: {a: natural_key, b: natural_key, pnl: money_amount}\n"
        "  links: {a: Strategy}\n"))
    issues = validate.check_annotations(o, proj)
    good = [i for i in issues if i.where.endswith("#kite_positions")]
    bad = {i.message.split(":")[0] if "edge" not in i.message else "edge": i.severity
           for i in issues if i.where.endswith("#bad")}
    assert good == []
    assert bad["edge"] == "error"                 # no Position-Strategy relation
    assert bad["pnl"] == "error"                  # money with no currency
    assert bad["key columns a, b"] == "warning"   # a compound key belongs in primary_key


def test_edges_follow_the_class_hierarchy_in_either_direction():
    o = model.load("trading")
    assert o.edge_allowed("Position", "Exchange") and o.edge_allowed("Exchange", "Position")
    assert not o.edge_allowed("Position", "Strategy")


def test_a_metric_without_a_label_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "rel", lambda p: str(p))
    models = tmp_path / "p" / "transform" / "models"
    models.mkdir(parents=True)
    (models / "s.yml").write_text("metrics:\n  - name: trials\n    type: simple\n"
                                  "    type_params: {measure: trials}\n")
    msgs = [i.message for i in validate.check_dbt(model.load("trading"), tmp_path / "p")]
    assert "metric has no label" in msgs


def test_okf_bundle_is_current():
    assert okf.build("trading", check=True) == []


def _node(i, k):
    return {"id": i, "kind": k, "name": i.split(":")[-1], "layer": "x", "label": i, "props": {}}


def _edge(s, d, k):
    return {"src": s, "dst": d, "kind": k, "props": {}}


def _toy_graph():
    return {"nodes": [_node("table:s.t", "Table"), _node("model:stg", "Model"),
                      _node("model:fct", "Model"), _node("col:model:fct.f", "Column"),
                      _node("strategy:s1", "Strategy"), _node("metric:m", "Metric"),
                      _node("exposure:e", "Exposure")],
            "edges": [_edge("table:s.t", "model:stg", "feeds"), _edge("model:stg", "model:fct", "feeds"),
                      _edge("model:fct", "col:model:fct.f", "has_column"),
                      _edge("strategy:s1", "col:model:fct.f", "reads"),
                      _edge("model:fct", "exposure:e", "feeds"), _edge("metric:m", "model:fct", "measures")]}


def test_downstream_follows_lineage_and_reverses_reads():
    reach = kg.downstream(_toy_graph(), {"table:s.t"})
    assert {"model:stg", "model:fct", "exposure:e", "strategy:s1"} <= reach


def test_neighbours_finds_by_name():
    res = kg.neighbours(_toy_graph(), "fct")
    assert res["seeds"] == ["model:fct"]
    assert "exposure:e" in {x["id"] for x in res["nodes"]}


def test_graph_builds_without_dbt_and_is_deterministic():
    a = kg.build_graph("trading", "trading-india", parse=False)
    b = kg.build_graph("trading", "trading-india", parse=False)
    assert a == b
    kinds = {x["kind"] for x in a["nodes"]}
    assert {"Concept", "Strategy", "Policy", "Upstream", "Decision"} <= kinds
    assert a["schema"]["extensions"]["node_kinds"]["Strategy"] == "Model"


def test_every_decision_has_its_own_number():
    """The graph keys a Decision by its number, and so does data-platform's: two ADR-0013s
    became one node, and one of the decisions vanished from both graphs."""
    for project in paths.root().glob("groups/*/projects/*"):
        numbers = [f.name[:8] for f in sorted((project / "decisions").glob("ADR-*.md"))]
        dupes = sorted({n for n in numbers if numbers.count(n) > 1})
        assert not dupes, f"{project.name}: {', '.join(dupes)} name more than one decision"
