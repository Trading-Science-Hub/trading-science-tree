"""The ontology chain from dlt extraction to the answers: each of lineage's five rules."""

from tst.kg import lineage
from tst.ontology import model


def _n(i, kind, layer="x", **props):
    return {"id": i, "kind": kind, "name": i.split(":")[-1].split(".")[-1], "layer": layer,
            "label": i, "props": props}


def _e(s, d, k):
    return {"src": s, "dst": d, "kind": k, "props": {}}


def _chain():
    """raw daily_bars (PriceBar) -> stg -> fct_daily_bars -> metric, exposure, strategy."""
    nodes = [_n("concept:PriceBar", "Concept"), _n("concept:Instrument", "Concept"),
             _n("concept:Strategy", "Concept"), _n("concept:Signal", "Concept"),
             _n("table:market_data.daily_bars", "Table", "ingest"),
             _n("table:seed.instruments", "Table", "seed"),
             _n("model:stg_bars", "Model", "staging"), _n("model:dim_instruments", "Model", "marts"),
             _n("model:fct_daily_bars", "Model", "marts"), _n("col:model:fct_daily_bars.close", "Column"),
             _n("metric:sessions", "Metric"), _n("metric:ratio", "Metric"),
             _n("exposure:review", "Exposure"), _n("strategy:s1", "Strategy")]
    edges = [_e("table:market_data.daily_bars", "concept:PriceBar", "instantiates"),
             _e("table:seed.instruments", "concept:Instrument", "instantiates"),
             _e("table:market_data.daily_bars", "model:stg_bars", "feeds"),
             _e("table:seed.instruments", "model:dim_instruments", "feeds"),
             _e("model:stg_bars", "concept:PriceBar", "realises"),
             _e("model:dim_instruments", "concept:Instrument", "realises"),
             _e("model:fct_daily_bars", "concept:PriceBar", "realises"),
             _e("model:stg_bars", "model:fct_daily_bars", "feeds"),
             _e("model:dim_instruments", "model:fct_daily_bars", "feeds"),
             _e("model:fct_daily_bars", "col:model:fct_daily_bars.close", "has_column"),
             _e("metric:sessions", "model:fct_daily_bars", "measures"),
             _e("metric:sessions", "metric:ratio", "feeds"),
             _e("model:fct_daily_bars", "exposure:review", "feeds"),
             _e("strategy:s1", "col:model:fct_daily_bars.close", "reads")]
    return {"nodes": nodes, "edges": edges}


def _rules(g):
    return sorted({b.rule for b in lineage.check(g, model.load("trading"))})


def test_an_unbroken_chain_has_no_breaks():
    assert lineage.check(_chain(), model.load("trading")) == []


def test_a_dlt_table_nothing_models_stops_the_chain_at_raw():
    g = _chain()
    g["nodes"].append(_n("table:market_data.orphan", "Table", "ingest"))
    g["edges"].append(_e("table:market_data.orphan", "concept:PriceBar", "instantiates"))
    assert _rules(g) == ["extracted"]


def test_a_model_without_a_concept_must_say_why():
    g = _chain()
    g["edges"] = [e for e in g["edges"] if (e["src"], e["kind"]) != ("model:dim_instruments", "realises")]
    assert "carried" in _rules(g)
    next(n for n in g["nodes"] if n["id"] == "model:dim_instruments")["props"]["ontology_exempt"] = "a lookup"
    assert _rules(g) == []


def test_a_class_change_needs_a_relation():
    g = _chain()
    g["edges"] = [e for e in g["edges"] if e["src"] != "model:fct_daily_bars" or e["kind"] != "realises"]
    g["edges"].append(_e("model:fct_daily_bars", "concept:Strategy", "realises"))   # PriceBar -> Strategy
    assert _rules(g) == ["continuous"]
    g["edges"][-1] = _e("model:fct_daily_bars", "concept:Signal", "realises")      # Signal-Instrument exists
    assert _rules(g) == []


def test_a_model_that_reaches_no_source_is_not_rooted():
    g = _chain()
    g["edges"] = [e for e in g["edges"] if e["src"] not in ("table:market_data.daily_bars", "table:seed.instruments")
                  or e["kind"] == "instantiates"]
    assert "rooted" in _rules(g)


def test_metrics_exposures_and_strategies_must_read_classed_models():
    g = _chain()
    g["edges"] = [e for e in g["edges"] if e["src"] != "model:fct_daily_bars" or e["kind"] != "realises"]
    next(n for n in g["nodes"] if n["id"] == "model:fct_daily_bars")["props"]["ontology_exempt"] = "x"
    breaks = {(b.rule, b.node) for b in lineage.check(g, model.load("trading"))}
    assert {("delivered", "metric:sessions"), ("delivered", "metric:ratio"),
            ("delivered", "exposure:review"), ("delivered", "strategy:s1")} <= breaks


def test_the_repo_chain_is_unbroken():
    from tst import paths

    graph = paths.project_dir("trading", "trading-india") / "kg" / "graph.json"
    assert lineage.check_file(graph, model.load("trading")) == []
