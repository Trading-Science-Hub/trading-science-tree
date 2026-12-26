---
name: add-metric
description: Add a metric to the dbt semantic layer (MetricFlow) without breaking additivity rules. Use when asked for a new KPI, measure or metric over the marts.
---

# Add a metric

1. Find the mart and its column roles: `tst kg query <mart>` (roles are on Column nodes).
2. Choose the aggregation the role allows:
   - `unit_price`, `ratio_statistic`, `probability`, `rate_fraction` — **never summed**. Average them
     as a ratio metric (sum ÷ count within one instrument/strategy). The two building-block simple
     metrics get `config: {meta: {ratio_component: true}}`.
   - `quantity`, counts, flags as 0/1 — additive.
   - log returns (`return_fraction`) add over time within one instrument, not across instruments.
3. Add the measure to the semantic model in `transform/models/semantic/sem_*.yml` and the metric
   below it (ratio metrics reference metrics in MetricFlow ≥ 1.12).
4. `uv run tst ontology validate` (rejects an exposed sum over a non-additive role),
   `uv run dbt parse --project-dir groups/trading/projects/trading-india/transform --profiles-dir groups/trading/projects/trading-india/transform`, then
   `uv run tst kg build` — the metric appears with `measures`/`grouped_by` edges.
5. Optional query (needs `uv sync --extra semantic`):
   `mf query --metrics <metric> --group-by metric_time__month` from `groups/trading/projects/trading-india/transform`.
