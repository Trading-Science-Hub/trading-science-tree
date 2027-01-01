"""trading-india's data-science module (manifest: ../../module.yaml).

Code here reads the desk's research record and, through the project package, its
warehouse. It never reads what `module.yaml` lists under `never_reads`. It writes only
under the project's gitignored `data/`. The upstreams in `../../vendor/` are references:
this package reimplements what it takes from them and imports none of them (rule 5).
"""
