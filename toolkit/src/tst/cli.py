"""`tst` — the trading-science-tree toolkit.

    tst run [--stages ...] [--budget N] [--no-ml]   the end-to-end pipeline
    tst loop run strategy-research [--budget N]     one research cycle, landed and graphed
    tst agents sync [--check] [--base REF]          CLAUDE.md -> every agent's context file
    tst pr report --base REF [--out-md F] [--out-json F] [--online] [--narrate]
    tst pr size --base REF | tst pr stack plan|build --base REF [--prefix P]   10-file PRs
    tst gate check --base REF | tst gate hook       path policy (CI and Claude Code hook)
    tst ledger verify [--base REF]                  the research ledger: chain, append-only, hold-out sealed
    tst kg build [--check] [--no-parse] | tst kg query NAME [--depth N]
    tst ontology validate | tst okf build [--check]
    tst vendor status [--offline] | fetch [--submodules] | lock | serve NAME [--dry-run|--warm]
    tst export data-platform --target PATH [--dry-run] [--force] [--platform-kinds-only]
    tst eval check                                  validate group eval cases
    tst data-science init [GROUP/PROJECT ...] | check   every project's data-science module
    tst rag build | ask "QUESTION" [--as-of D] [--generator G] | eval [--check] | status   the RAG (ADR-0017)
    tst portfolio status | land | review [--warehouse] [--snapshot DIR]   Kite read-only review
    tst kite login [--push] [--paste] | pull [--out DIR] | status [--check]   Kite Connect, read-only (ADR-0015)
    tst attribution fix FILE | check --base REF [--body-env NAME] | install   co-author rule
    tst coderabbit sync [--pr N ...] [--as USER] [--dry-run]   CodeRabbit comments -> project issues
    tst platform prepare | run -- PF_ARGS | check [--only NAME] | sync [--check]   data-platform's pf at its pin
    tst platform publish --target DP [--json F] [--message F] [--body F]   rebuild data-platform's copy (ADR-0014)
    tst platform follow [--target DP] [--json F] [--write] [--body F]      has its engine passed the pin?
    tst state                                       print STATE.md
    tst mcp                                         serve the desk over MCP (stdio)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tst import paths


def _cmd_run(a) -> int:
    from trading_india import pipeline  # noqa: PLC0415
    done = pipeline.run(a.stages or pipeline.STAGES, budget=a.budget, with_ml=not a.no_ml)
    print("stages:", ", ".join(done))
    return 0


def _cmd_data_science(a) -> int:
    from tst import data_science  # noqa: PLC0415
    targets = []
    for t in a.projects:
        group, _, project = t.partition("/")
        if project not in paths.projects(group):
            print(f"data-science: no project {t!r} (GROUP/PROJECT)", file=sys.stderr)
            return 2
        targets.append((group, project))
    if a.action == "init":
        for group, project in targets or [(g, p) for g in paths.groups() for p in paths.projects(g)]:
            wrote = data_science.init(group, project)
            print(f"{group}/{project}: " + (", ".join(wrote) if wrote else "module already there"))
    problems = data_science.check(targets or None)
    for pr in problems:
        print(pr)
    print("data-science modules: " + (f"{len(problems)} problem(s)" if problems else "ok"))
    return 1 if problems else 0


def _cmd_rag(a) -> int:
    from trading_india_ds.rag import cli as rag  # noqa: PLC0415
    return rag.main(a.args)


def _cmd_portfolio(a) -> int:
    from trading_india.portfolio import review as rv  # noqa: PLC0415
    from trading_india.sources import kite, nse_bse  # noqa: PLC0415
    if a.action == "status":
        for label, mod, hint in (("Kite", kite, "ask an agent to run the hedge-fund-manager skill "
                                                 "(Kite MCP, read-only), or see docs/kite.md"),
                                 ("Live-NSE-BSE", nse_bse, "optional: connect the live-nse-bse MCP "
                                                           "(docs/live-nse-bse.md)")):
            snaps = mod.snapshot_dirs()
            print(f"{label} snapshot root: {mod.snapshot_root()}")
            if not snaps:
                print(f"  no snapshots yet: {hint}")
            for d, folder in snaps:
                files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.json"))
                print(f"  {d}: {len(files)} file(s): {', '.join(files[:8])}{' …' if len(files) > 8 else ''}")
        return 0
    if a.action == "land":
        from trading_india import pipeline  # noqa: PLC0415
        pipeline.portfolio_land()
        print("landed Kite and Live-NSE-BSE snapshots; built tag:portfolio and tag:live_market")
        return 0
    if a.warehouse:
        book = rv.load_warehouse()
    else:
        folder = Path(a.snapshot) if a.snapshot else rv.latest_snapshot()
        if folder is None:
            print(f"no Kite snapshot under {kite.snapshot_root()}; see `tst portfolio status`",
                  file=sys.stderr)
            return 1
        book = rv.load_snapshot(folder, Path(a.market) if a.market else None)
    result = rv.review(book)
    md, js = rv.write(result, Path(a.out) if a.out else None)
    print(result.to_json() if a.json else result.to_markdown())
    print(f"\nwritten: {md} and {js.name}", file=sys.stderr)
    return 0


def _cmd_kite(a) -> int:
    import os  # noqa: PLC0415

    from trading_india.portfolio import kite_connect as kc  # noqa: PLC0415
    from trading_india.sources import kite  # noqa: PLC0415

    secrets = Path(a.secrets).expanduser() if a.secrets else None
    if a.action == "login":
        return kc.login(secrets, push=a.push, paste=a.paste, port=a.port,
                        browser=not a.no_browser, repo=a.repo)
    if a.action == "status":
        return kc.status(secrets, check=a.check)
    if a.action == "runs":
        return kc.runs(limit=a.limit, repo=a.repo, kite_root=Path(a.out) if a.out else None,
                       identity=Path(a.identity).expanduser() if a.identity else None)
    c = kc.credentials(secrets)
    if not c["api_key"] or not c["access_token"]:
        print("kite pull: no API key or access token (secrets.toml [kite], or KITE_API_KEY and "
              "KITE_ACCESS_TOKEN); run `uv run tst kite login`", file=sys.stderr)
        return 2
    gha = bool(os.environ.get("GITHUB_ACTIONS"))
    try:
        got = kc.pull(kc.Client(c["api_key"], c["access_token"]),
                      root=Path(a.out) if a.out else kite.snapshot_root(),
                      history_days=a.history_days, expected_user=c["user_id"])
    except kc.TokenExpired:
        print(("::error::" if gha else "kite pull: ") + kc.LOGIN_HINT, file=sys.stderr)
        return 3
    except PermissionError as e:
        print(("::error::" if gha else "kite pull: ") + str(e), file=sys.stderr)
        return 2
    shown = kc.public(got.endpoints)   # statuses and counts only: logs of this repository are public
    for e in shown:
        print(f"{e['status']:<8} {e['rows']:>6}  {e['endpoint']}"
              + (f"  ({e['instruments']} instruments)" if "instruments" in e else "")
              + (f"  ({e['error']})" if e.get("error") else ""))
    if a.json:
        Path(a.json).write_text(json.dumps({"folder": got.folder.name, "endpoints": shown},
                                           indent=1), encoding="utf-8")
    print(f"kite pull: {len(got.endpoints)} request(s) into {got.folder.name}/", file=sys.stderr)
    return 0 if got.ok else 1


def _cmd_loop(a) -> int:
    if a.loop != "strategy-research":
        print(f"unknown loop {a.loop!r}; loops: strategy-research", file=sys.stderr)
        return 2
    from trading_india import pipeline  # noqa: PLC0415
    budget = a.budget
    if budget is None:
        cfg = paths.load_yaml(paths.group_dir("trading") / "loops.yaml")
        budget = int(((cfg.get("loops") or {}).get("strategy-research") or {}).get("budget", 3))
    stages = ["loop", "land", "research", "graph"]
    if a.with_data:
        stages = ["ingest", "transform", "science", *stages]
    pipeline.run(stages, budget=budget, with_ml=not a.no_ml)
    print((paths.root() / "STATE.md").read_text(encoding="utf-8")[:4000])
    return 0


def _cmd_agents(a) -> int:
    from tst import agents_sync  # noqa: PLC0415
    if a.hook:
        # Claude Code PostToolUse: re-sync only when the canonical file, agents.yaml or a skill changed.
        try:
            event = json.load(sys.stdin)
        except json.JSONDecodeError:
            return 0
        target = (event.get("tool_input") or {}).get("file_path", "")
        try:
            rel = paths.rel(Path(target))
        except ValueError:
            return 0
        cfg = agents_sync.load_config()
        watched = rel in (cfg.canonical, "agents.yaml", cfg.mcp_source) or any(
            rel.startswith(d.rstrip("/") + "/") for d in cfg.skill_dirs)
        if not watched:
            return 0
        res = agents_sync.sync(write=True)
        if not res.clean:
            print(f"tst agents sync: {agents_sync.report(res, False)}")
        return 0
    res = agents_sync.sync(write=not a.check, base=a.base)
    print(agents_sync.report(res, a.check))
    if res.skill_conflicts:
        return 1
    return 1 if (a.check and not res.clean) else 0


def _cmd_pr(a) -> int:
    from tst import pr_report  # noqa: PLC0415
    r = pr_report.analyse(a.base, a.head, online=a.online, parse=not a.no_parse, narrate=a.narrate)
    md = pr_report.write(r, a.out_md, a.out_json)
    if not a.out_md:
        print(md)
    else:
        print(f"verdict: {r.verdict} · readiness {r.readiness}/100 · {len(r.files)} file(s)")
    return 1 if (a.fail_on_block and r.verdict == "block") else 0


def _cmd_gate(a) -> int:
    from tst import gate  # noqa: PLC0415
    if a.action == "hook":
        return gate.hook()
    findings = gate.check(a.base, a.head)
    for f in findings:
        if f.severity != "info" or a.verbose:
            print(f"{f.severity:6} {f.rule:11} {f.path}: {f.message}")
    v = gate.verdict(findings)
    print(f"gate: {v}")
    return 1 if v == "block" else 0


def _cmd_kg(a) -> int:
    from tst.kg import build  # noqa: PLC0415
    if a.action == "query":
        group, project = a.project.split("/") if a.project else ("trading", "trading-india")
        res = build.neighbours(build.load_graph(group, project), a.name, depth=a.depth)
        for n in res["nodes"]:
            mark = "*" if n["id"] in res["seeds"] else " "
            print(f"{mark} {n['kind']:12} {n['id']}")
        for e in res["edges"]:
            print(f"    {e['src']} -[{e['kind']}]-> {e['dst']}")
        return 0 if res["seeds"] else 1
    stale = build.build_all(parse=not a.no_parse, check=a.check)
    if a.check:
        print("knowledge graph current" if not stale else "stale: " + ", ".join(stale))
        return 1 if stale else 0
    print("wrote: " + (", ".join(stale) if stale else "nothing changed"))
    return 0


def _cmd_ontology(a) -> int:
    from tst.ontology.validate import validate_all  # noqa: PLC0415
    bad = 0
    for g, issues in validate_all().items():
        for i in issues:
            print(f"{g}: {i.severity:7} {i.where}: {i.message}")
            bad += i.severity == "error"
        if not issues:
            print(f"{g}: conformant")
    return 1 if bad else 0


def _cmd_okf(a) -> int:
    from tst.ontology import okf  # noqa: PLC0415
    stale = [s for g in paths.groups() for s in okf.build(g, check=a.check)]
    if a.check:
        print("okf current" if not stale else "stale: " + ", ".join(stale))
        return 1 if stale else 0
    print(f"okf: {len(stale)} file(s) written")
    return 0


def _cmd_vendor(a) -> int:
    from tst import vendor  # noqa: PLC0415
    if a.action == "serve":
        if len(a.names) != 1:
            print("vendor serve needs one upstream name", file=sys.stderr)
            return 2
        return vendor.serve(a.names[0], dry_run=a.dry_run, warm=a.warm)
    if a.action == "fetch":
        for line in vendor.fetch(submodules=a.submodules, names=a.names or None):
            print(line)
        return 0
    if a.action == "lock":
        moved = vendor.lock(a.names or None)
        print("\n".join(moved) or "pins unchanged")
        return 0
    drifts = vendor.status(online=not a.offline)
    print(vendor.table(drifts))
    if a.json:
        print(json.dumps([vars(d) for d in drifts], indent=2))
    return 0


def _cmd_export(a) -> int:
    from tst import export  # noqa: PLC0415
    plan = export.export(Path(a.target), group=a.group, dry_run=a.dry_run, force=a.force,
                         platform_kinds_only=a.platform_kinds_only)
    print(export.render(plan, a.dry_run))
    return 0


def _cmd_eval(a) -> int:
    bad = 0
    for g in paths.groups():
        for f in sorted((paths.group_dir(g) / "evals").glob("*.json")):
            try:
                case = json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                print(f"{paths.rel(f)}: invalid JSON: {exc}")
                bad += 1
                continue
            missing = [k for k in ("name", "agent", "why", "input", "expect") if k not in case]
            if missing or case.get("name") != f.stem:
                print(f"{paths.rel(f)}: missing {missing}" if missing else f"{paths.rel(f)}: name != file stem")
                bad += 1
            else:
                print(f"{paths.rel(f)}: ok ({case['agent']})")
    return 1 if bad else 0


def _cmd_stack(a) -> int:
    from tst import stack  # noqa: PLC0415
    return stack.main(a.stack_action, a.base, a.head, a.prefix, a.json, a.bodies, a.force)


def _cmd_attribution(a) -> int:
    from tst import attribution  # noqa: PLC0415
    return attribution.main(a.action, a.file, a.base, a.head, a.body_env)


def _cmd_coderabbit(a) -> int:
    from tst import coderabbit  # noqa: PLC0415
    return coderabbit.main(a.action, a.pr, a.as_user, a.dry_run, a.repo, a.project_owner, a.project,
                           a.author)


def _cmd_ledger(a) -> int:
    from tst import ledger  # noqa: PLC0415
    return ledger.main(a.base)


def _cmd_platform(a) -> int:
    if a.action in ("publish", "follow"):
        from tst import platform_sync  # noqa: PLC0415
        return platform_sync.main(a.action, a.args)
    from tst import platform  # noqa: PLC0415
    return platform.main(a.action, a.args, a.no_prepare, a.only)


def _cmd_state(a) -> int:
    f = paths.root() / "STATE.md"
    print(f.read_text(encoding="utf-8") if f.exists() else "no STATE.md yet: run `tst loop run strategy-research`")
    return 0


def _cmd_recce(a) -> int:
    from tst import recce  # noqa: PLC0415

    if a.action == "serve":
        return recce.serve(Path(a.state) if a.state else None, port=a.port)
    if a.action == "base":
        try:
            meta = recce.prepare_base(a.ref, Path(a.out) if a.out else None)
        except recce.ReviewError as e:
            print(f"recce base: {e}", file=sys.stderr)
            return 2
        print(f"recce base: {meta['commit'][:12]} built; reuse it with --base-from")
        return 0
    try:
        rv = recce.review(a.base, a.head, Path(a.out) if a.out else None, pr_url=a.pr_url,
                          base_branch=a.base_branch, head_branch=a.head_branch,
                          base_from=Path(a.base_from) if a.base_from else None,
                          keep=a.keep_worktrees)
    except recce.ReviewError as e:
        print(f"recce review: {e}", file=sys.stderr)
        return 2
    for c in rv.checks:
        print(f"{c['status']:<9} {'moved' if c.get('changed') else '':<5} {c['type']:<17} {c['name']}")
    out = Path(rv.out)
    if a.comment:
        summary = (out / recce.SUMMARY_FILE).read_text(encoding="utf-8") \
            if (out / recce.SUMMARY_FILE).exists() else ""
        Path(a.comment).write_text(recce.comment(rv, summary, run_url=a.run_url), encoding="utf-8")
    print(f"recce review: {len(rv.checks)} check(s) on {rv.head[:12]} against "
          f"{rv.merge_base[:12]}; " + ("ok" if rv.ok else
                                     f"{len(rv.failed) + len(rv.missing)} couldn't run")
          + f"; {out / recce.STATE_FILE}", file=sys.stderr)
    return 0 if rv.ok else 1


def _cmd_mcp(a) -> int:
    from tst import mcp_server  # noqa: PLC0415
    mcp_server.main()
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tst", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run pipeline stages")
    r.add_argument("--stages", nargs="*")
    r.add_argument("--budget", type=int, default=3)
    r.add_argument("--no-ml", action="store_true")
    r.set_defaults(fn=_cmd_run)

    lp = sub.add_parser("loop", help="run a loop")
    lsub = lp.add_subparsers(dest="loop_action", required=True)
    lr = lsub.add_parser("run")
    lr.add_argument("loop")
    lr.add_argument("--budget", type=int)
    lr.add_argument("--no-ml", action="store_true")
    lr.add_argument("--with-data", action="store_true", help="ingest + transform + science first")
    lr.set_defaults(fn=_cmd_loop)

    ag = sub.add_parser("agents", help="agent context sync")
    asub = ag.add_subparsers(dest="agents_action", required=True)
    s = asub.add_parser("sync")
    s.add_argument("--check", action="store_true")
    s.add_argument("--base", help="PR base ref; the side of a skill this PR changed wins")
    s.add_argument("--hook", action="store_true", help="Claude Code PostToolUse mode (reads stdin)")
    s.set_defaults(fn=_cmd_agents)

    pr = sub.add_parser("pr", help="PR impact report")
    prs = pr.add_subparsers(dest="pr_action", required=True)
    rep = prs.add_parser("report")
    rep.add_argument("--base", required=True)
    rep.add_argument("--head", default="HEAD", help="a ref, or WORKTREE for uncommitted changes")
    rep.add_argument("--out-md")
    rep.add_argument("--out-json")
    rep.add_argument("--online", action="store_true", help="check upstream drift with git ls-remote")
    rep.add_argument("--no-parse", action="store_true", help="reuse the existing dbt manifest")
    rep.add_argument("--narrate", action="store_true", help="add a 3-sentence Claude summary")
    rep.add_argument("--fail-on-block", action="store_true")
    rep.set_defaults(fn=_cmd_pr)
    sz = prs.add_parser("size", help="count the files a PR changes against the limit (rule 9)")
    sz.add_argument("--base", default="origin/main")
    sz.add_argument("--head", default="HEAD", help="a ref, or WORKTREE for uncommitted changes")
    sz.set_defaults(fn=_cmd_stack, stack_action="size", prefix=None, json=False, bodies=None,
                    force=False)
    st = prs.add_parser("stack", help="split a change of more than the limit into stacked PRs")
    st.add_argument("stack_action", choices=["plan", "build"])
    st.add_argument("--base", default="origin/main")
    st.add_argument("--head", default="HEAD")
    st.add_argument("--prefix", help="branch prefix, e.g. stack/my-change")
    st.add_argument("--json", action="store_true")
    st.add_argument("--bodies", help="write a PR description per stack into this folder")
    st.add_argument("--force", action="store_true", help="build: move branches that exist")
    st.set_defaults(fn=_cmd_stack)

    gt = sub.add_parser("gate", help="path policy")
    gt.add_argument("action", choices=["check", "hook"])
    gt.add_argument("--base", default="origin/main")
    gt.add_argument("--head", default="HEAD")
    gt.add_argument("-v", "--verbose", action="store_true")
    gt.set_defaults(fn=_cmd_gate)

    lg = sub.add_parser("ledger", help="the research ledger (rule 2)")
    lg.add_argument("action", choices=["verify"])
    lg.add_argument("--base", help="also check append-only and the sealed hold-out since this ref")
    lg.set_defaults(fn=_cmd_ledger)

    k = sub.add_parser("kg", help="knowledge graph")
    k.add_argument("action", choices=["build", "query"])
    k.add_argument("name", nargs="?")
    k.add_argument("--check", action="store_true")
    k.add_argument("--no-parse", action="store_true")
    k.add_argument("--depth", type=int, default=1)
    k.add_argument("--project", help="group/project (default trading/trading-india)")
    k.set_defaults(fn=_cmd_kg)

    o = sub.add_parser("ontology", help="ontology conformance")
    o.add_argument("action", choices=["validate"])
    o.set_defaults(fn=_cmd_ontology)

    ok = sub.add_parser("okf", help="OKF bundle")
    ok.add_argument("action", choices=["build"])
    ok.add_argument("--check", action="store_true")
    ok.set_defaults(fn=_cmd_okf)

    v = sub.add_parser("vendor", help="pinned upstreams")
    v.add_argument("action", choices=["status", "fetch", "lock", "serve"])
    v.add_argument("names", nargs="*")
    v.add_argument("--dry-run", action="store_true", help="serve: print the command, run nothing")
    v.add_argument("--warm", action="store_true", help="serve: build the environment and exit")
    v.add_argument("--submodules", action="store_true")
    v.add_argument("--offline", action="store_true")
    v.add_argument("--json", action="store_true")
    v.set_defaults(fn=_cmd_vendor)

    ex = sub.add_parser("export", help="export to another platform")
    ex.add_argument("platform", choices=["data-platform"])
    ex.add_argument("--target", required=True)
    ex.add_argument("--group", default="trading")
    ex.add_argument("--dry-run", action="store_true")
    ex.add_argument("--force", action="store_true")
    ex.add_argument("--platform-kinds-only", action="store_true")
    ex.set_defaults(fn=_cmd_export)

    e = sub.add_parser("eval", help="group eval cases")
    e.add_argument("action", choices=["check"])
    e.set_defaults(fn=_cmd_eval)

    ds = sub.add_parser("data-science", help="every project's data-science module (docs/data-science.md)")
    ds.add_argument("action", choices=["init", "check"])
    ds.add_argument("projects", nargs="*", help="GROUP/PROJECT (default: every project)")
    ds.set_defaults(fn=_cmd_data_science)

    rg = sub.add_parser("rag", add_help=False,
                        help="trading-india's RAG over the desk's record (ADR-0017; tst rag --help)")
    rg.add_argument("args", nargs=argparse.REMAINDER, help="build | ask | eval | status, and their options")
    rg.set_defaults(fn=_cmd_rag)

    pf = sub.add_parser("portfolio", help="read-only Kite portfolio review (ADR-0010)")
    pf.add_argument("action", choices=["status", "land", "review"])
    pf.add_argument("--warehouse", action="store_true", help="review from the portfolio marts")
    pf.add_argument("--snapshot", help="a data/kite/<date> folder (default: the latest)")
    pf.add_argument("--market", help="a data/nse_bse/<date> folder (default: the latest on or "
                                     "before the Kite snapshot)")
    pf.add_argument("--out", help="report folder (default: data/reports/portfolio)")
    pf.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    pf.set_defaults(fn=_cmd_portfolio)

    k = sub.add_parser("kite", help="Kite Connect, read-only: login, pull, status, runs (ADR-0015)")
    k.add_argument("action", choices=["login", "pull", "status", "runs"])
    k.add_argument("--secrets", help="the secrets file (default: secrets.toml, or TST_SECRETS)")
    k.add_argument("--push", action="store_true",
                   help="login: also set the token, API key and salt in the `kite` environment")
    k.add_argument("--paste", action="store_true", help="login: paste the redirect URL instead")
    k.add_argument("--port", type=int, default=5010, help="login: the redirect's local port")
    k.add_argument("--no-browser", action="store_true", help="login: print the URL only")
    k.add_argument("--repo", help="login --push, runs: OWNER/REPO (default: this clone's)")
    k.add_argument("--out", help="pull, runs: the snapshot root (default: data/kite, or KITE_SNAPSHOT_DIR)")
    k.add_argument("--history-days", type=int, default=400, help="pull: days of daily candles")
    k.add_argument("--json", help="pull: write the endpoints' statuses here")
    k.add_argument("--check", action="store_true", help="status: ask Kite whether it accepts the token")
    k.add_argument("--limit", type=int, default=5, help="runs: how many of the newest daily runs")
    k.add_argument("--identity", help="runs: the age identity file (default: secrets.toml "
                                      "age_identity, or ~/.config/age/kite.txt)")
    k.set_defaults(fn=_cmd_kite)

    rc = sub.add_parser("recce", help="Recce data diff against a base built from synthetic data (ADR-0016)")
    rc.add_argument("action", choices=["review", "base", "serve"])
    rc.add_argument("--base", default="origin/main",
                    help="review: the ref to compare against; its merge-base with --head is built")
    rc.add_argument("--head", default="HEAD", help="review: the commit to review (default HEAD)")
    rc.add_argument("--ref", default="HEAD", help="base: the commit to build as a base (default HEAD)")
    rc.add_argument("--out", help="review: the review directory (default .recce/); "
                    "base: where the prepared base goes (default .recce/base/)")
    rc.add_argument("--base-from", help="review: a prepared base (`tst recce base`), reused when it "
                    "was built from the merge-base")
    rc.add_argument("--pr-url", default="", help="review: the pull request, for Recce's state file")
    rc.add_argument("--base-branch", default="", help="review: the base branch's name")
    rc.add_argument("--head-branch", default="", help="review: the head branch's name")
    rc.add_argument("--comment", help="review: also write the pull request comment here")
    rc.add_argument("--run-url", default="", help="review: the CI run holding the state file")
    rc.add_argument("--keep-worktrees", action="store_true",
                    help="review: keep both builds' worktrees, for debugging")
    rc.add_argument("--state", help="serve: the state file (default .recce/recce_state.json)")
    rc.add_argument("--port", type=int, default=8000, help="serve: the local port")
    rc.set_defaults(fn=_cmd_recce)

    at = sub.add_parser("attribution", help="whatifnse as co-author, no Claude Code line (rule 8)")
    at.add_argument("action", choices=["fix", "check", "install"])
    at.add_argument("file", nargs="?", help="fix: the commit message file git passes the hook")
    at.add_argument("--base", default="origin/main")
    at.add_argument("--head", default="HEAD")
    at.add_argument("--body-env", help="check: environment variable holding the PR description")
    at.set_defaults(fn=_cmd_attribution)

    from tst import coderabbit as cr  # noqa: PLC0415
    c = sub.add_parser("coderabbit", help="CodeRabbit review comments -> issues on the org project")
    c.add_argument("action", choices=["sync"])
    c.add_argument("--pr", type=int, action="append", help="only this PR (repeatable); default: every PR")
    c.add_argument("--as", dest="as_user", help="post with this account's gh login (whatifnse)")
    c.add_argument("--dry-run", action="store_true", help="print the changes, post nothing")
    c.add_argument("--repo", default=cr.REPO)
    c.add_argument("--project-owner", default=cr.PROJECT_OWNER)
    c.add_argument("--project", type=int, default=cr.PROJECT_NUMBER)
    c.add_argument("--author", default=cr.AUTHOR, help="the only account the sync posts as")
    c.set_defaults(fn=_cmd_coderabbit)

    pl = sub.add_parser("platform", help="data-platform's pf, at its pin, on this group (ADR-0012)")
    pl.add_argument("action", choices=["prepare", "run", "check", "sync", "publish", "follow"])
    pl.add_argument("--no-prepare", action="store_true", help="reuse the workspace as it is")
    pl.add_argument("--only", action="append", help="check: only checks whose name starts with this")
    pl.add_argument("args", nargs=argparse.REMAINDER, help="run: the pf command and its arguments")
    pl.set_defaults(fn=_cmd_platform)

    sub.add_parser("state", help="print STATE.md").set_defaults(fn=_cmd_state)
    sub.add_parser("mcp", help="serve the desk over MCP").set_defaults(fn=_cmd_mcp)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["rag"]:     # the module's own parser, --help included
        return _cmd_rag(argparse.Namespace(args=argv[1:]))
    a = parser().parse_args(argv)
    if a.cmd == "kg" and a.action == "query" and not a.name:
        parser().error("kg query needs a NAME")
    return int(a.fn(a) or 0)


if __name__ == "__main__":
    sys.exit(main())
