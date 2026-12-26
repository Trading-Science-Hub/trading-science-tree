# data-platform integration kit

The pattern, the contract and the three ways to integrate (export, adopt by URL, run
side by side) are in [docs/integration.md](../../docs/integration.md). This folder is
the short version for whoever opens the platform PR.

```bash
# from this repository
uv run tst ontology validate && uv run tst kg build --check && uv run pytest -q
uv run tst export data-platform --target /path/to/data-platform --dry-run
uv run tst export data-platform --target /path/to/data-platform --platform-kinds-only

# in the platform checkout
uv sync
uv run pf check
uv run pf group verify trading
uv run pf kg build trading trading-india
```

What the export guarantees:
- It writes only under `groups/trading/`.
- It never touches the platform's `vendor/` pins or `provenance/` trail, and it
  never commits.
- It adds `pf` to the project dependencies, which switches `@annotate` to the platform
  registry.
- It adds the platform dbt macro path.
- It folds this repo's graph extension kinds into platform kinds.

What stays a human decision on the platform side:
- moving the group from `lifecycle: provisioned` to `active` (`pf group set-state trading active`);
- raising any loop's autonomy;
- any vendor pin.
