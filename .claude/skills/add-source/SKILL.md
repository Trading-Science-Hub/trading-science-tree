---
name: add-source
description: Add a new dlt data source to the project with ontology annotations, a dbt staging model and knowledge-graph lineage. Use when asked to ingest a new dataset, API or file.
---

# Add a data source

1. **Ontology first.** Decide the concept the rows are (`tst kg query <Concept>` or
   `groups/trading/okf/index.md`). New concept or role → `groups/trading/ontology/extension.yaml`,
   then `uv run tst okf build` and `uv run tst ontology validate`.
2. **dlt resource** in `groups/trading/projects/trading-india/src/trading_india/sources/<name>.py`, modelled on `market_data.py`:
   `@annotate(concept=..., source="<name>", roles={col: role}, links={fk_col: Class}, grain=...)`
   above `@dlt.resource(primary_key=..., write_disposition="merge")`. Raw only: no joins, no
   derived columns, no unit conversion — dbt owns those. Incremental cursors via dlt state.
   Register the module in `sources/__init__.py` and a stage call in `pipeline.py`.
3. **dbt**: `transform/models/staging/<name>/_<name>__sources.yml` (with `meta.ontology_class`),
   `stg_<name>__<table>.sql` (rename, cast, nothing else) and `_<name>__models.yml` with column
   `meta.role` / `meta.links_to` and tests (unique + not_null on the key).
4. **Verify**: `uv run tst run --stages ingest transform`, `uv run tst ontology validate`,
   `uv run tst kg build`, then `tst kg query <source>` shows source → staging → marts lineage.
5. Secrets (API keys) come from the environment or `.dlt/secrets.toml` (gitignored, gate-blocked).
