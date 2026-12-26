"""`tst platform`: data-platform's pf, at its pin, in a throwaway workspace (ADR-0012)."""

import subprocess
import tomllib

import pytest
from tst import export, paths, platform, vendor


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def fake_platform(tmp_path, monkeypatch):
    """A one-commit repository shaped like data-platform, locked as the engine."""
    up = tmp_path / "upstream"
    (up / "platform" / "src" / "pf").mkdir(parents=True)
    (up / "platform" / "src" / "pf" / "__init__.py").write_text("")
    (up / "platform" / "dbt" / "macros").mkdir(parents=True)
    (up / "groups").mkdir()
    (up / "groups" / "README.md").write_text("groups\n")
    _git(up, "init", "-q", "-b", "main")
    _git(up, "add", "-A")
    _git(up, "commit", "-q", "-m", "platform")
    pin = _git(up, "rev-parse", "HEAD")
    engine = vendor.Upstream("data-platform", str(up), "vendor/data-platform", pin,
                             engine={"cli": "pf", "python": "3.12"})
    monkeypatch.setattr(vendor, "load", lambda text=None: [engine])
    monkeypatch.setenv("TST_PLATFORM_DIR", str(tmp_path / "ws"))
    return pin


def test_prepare_exports_the_group_at_the_pin_and_starts_clean(fake_platform):
    before = _git(paths.root(), "status", "--porcelain")
    w = platform.prepare(sync=False)
    assert _git(w.path, "rev-parse", "HEAD^") == fake_platform            # one export commit on the pin
    assert (w.path / "groups" / "trading" / "group.yaml").exists()
    assert _git(w.path, "status", "--porcelain") == ""                     # the export is tracked
    assert "trading-india" in w.projects
    (w.path / "stray.txt").write_text("left by a previous run")
    (w.path / "groups" / "README.md").write_text("edited")
    w = platform.prepare(sync=False)
    assert not (w.path / "stray.txt").exists()
    assert (w.path / "groups" / "README.md").read_text() == "groups\n"
    assert _git(w.path, "rev-parse", "HEAD^") == fake_platform
    assert _git(paths.root(), "status", "--porcelain") == before           # this repository is untouched


def test_checks_are_scoped_to_the_group_and_only_required_ones_gate(fake_platform, monkeypatch):
    w = platform.Workspace(platform.workspace_dir(platform.upstream()), fake_platform, ["trading-india"],
                           [platform.Step("environment", True)])
    calls = []

    def fake_pf(_w, args, capture=True):
        calls.append(args)
        bad = args[0] == "loop"                                            # only the optional check fails
        return subprocess.CompletedProcess(args, 1 if bad else 0, "", "")
    monkeypatch.setattr(platform, "pf", fake_pf)
    results = platform.check(w)
    assert ["check", "--group", "trading", "--project", "trading-india", "--no-impact"] in calls
    assert ["air", "gate", "trading", "trading-india"] in calls and ["tokens", "--group", "trading"] in calls
    assert not platform.failed(results)
    assert "warn  loops" in platform.report(results, fake_platform)
    monkeypatch.setattr(platform, "pf", lambda _w, args, capture=True:
                        subprocess.CompletedProcess(args, int(args[0] == "arch"), "map is stale", ""))
    results = platform.check(w)
    assert platform.failed(results) and "FAIL  architecture trading-india" in platform.report(results, "x")


def test_the_dora_check_judges_files_and_records_nothing(fake_platform, monkeypatch):
    w = platform.Workspace(platform.workspace_dir(platform.upstream()), fake_platform, ["trading-india"],
                           [platform.Step("environment", True)])
    calls = []
    monkeypatch.setattr(platform, "pf", lambda _w, args, capture=True:
                        calls.append(args) or subprocess.CompletedProcess(args, 0, "", ""))
    platform.check(w, only=["dora"])
    assert calls == [["dora", "audit", "trading", "trading-india", "--no-run", "--no-record"]]
    dora = next(c for c in platform.checks(["trading-india"]) if c.name.startswith("dora"))
    assert dora.required, "a breached DORA article fails `tst platform check`"


def test_the_architecture_check_builds_the_graph_first(fake_platform, monkeypatch):
    w = platform.Workspace(platform.workspace_dir(platform.upstream()), fake_platform, ["trading-india"],
                           [platform.Step("environment", True)])
    calls = []
    monkeypatch.setattr(platform, "pf", lambda _w, args, capture=True:
                        calls.append(args) or subprocess.CompletedProcess(args, 0, "", ""))
    platform.check(w, only=["architecture"])
    assert calls == [["kg", "build", "trading", "trading-india"], ["arch", "trading", "trading-india", "--check"]]


def test_sync_brings_back_the_maps_pf_makes_and_check_writes_nothing(fake_platform, tmp_path, monkeypatch):
    w = platform.prepare(sync=False)
    here = tmp_path / "repo"
    monkeypatch.setattr(paths, "root", lambda: here)
    calls = []

    def fake_pf(_w, args, capture=True):
        calls.append(args)
        out = {"harness": ["HARNESS.md", "projects/trading-india/HARNESS.md"],
               "arch": ["projects/trading-india/kg/architecture.md"]}.get(args[0], [])
        for f in out:
            (w.path / "groups" / "trading" / f).parent.mkdir(parents=True, exist_ok=True)
            (w.path / "groups" / "trading" / f).write_text(f"{f} at the pin\n")
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(platform, "pf", fake_pf)
    stale = platform.sync(w, check_only=True)
    assert not any(s.ok for s in stale) and not here.exists()                  # --check writes nothing
    steps = platform.sync(w)
    assert all(s.ok for s in steps)
    assert (here / "groups/trading/projects/trading-india/kg/architecture.md").read_text().endswith("pin\n")
    assert calls.index(["harness", "trading"]) < calls.index(["arch", "trading", "trading-india"])
    assert ["kg", "build", "trading", "trading-india"] in calls
    assert all(s.ok and s.detail == "current" for s in platform.sync(w, check_only=True))
    assert not (here / "groups/trading/projects/trading-india/kg/graph.json").exists()  # never brought back


def test_every_map_sync_writes_is_a_generated_path():
    from tst import gate
    for files, _ in platform.GENERATED:
        for f in files:
            rel = "groups/trading/" + f.format(p="trading-india")
            assert ("generated" in {rule for rule, _ in gate.classify(rel)}), rel


def test_a_failed_sync_skips_the_checks_and_fails():
    w = platform.Workspace(platform.Path("."), "abc", ["trading-india"],
                           [platform.Step("environment", False, "no network")])
    results = platform.check(w)
    assert platform.failed(results) and all(r.skipped for r in results[1:])


def test_flags_before_the_double_dash_belong_to_tst():
    assert platform.split("run", ["--no-prepare", "--", "kg", "build"]) == (["kg", "build"], True, [])
    assert platform.split("run", ["check", "--group", "trading"]) == (["check", "--group", "trading"], False, [])
    assert platform.split("check", ["--no-prepare", "--only", "graph"]) == ([], True, ["graph"])
    with pytest.raises(SystemExit, match="unknown option --group"):
        platform.split("check", ["--group", "x"])


def test_exactly_one_upstream_is_the_engine(monkeypatch):
    two = [vendor.Upstream(n, "u", "p", "c" * 40, engine={"cli": "pf"}) for n in ("a", "b")]
    monkeypatch.setattr(vendor, "load", lambda text=None: two)
    with pytest.raises(SystemExit, match="exactly one upstream"):
        platform.upstream()


def test_export_adds_pf_without_breaking_extras_or_comments():
    src = '[project]\nname = "p"\ndependencies = [\n    "dlt[duckdb]>=1.4",  # [extras]\n    "b",\n]\n'
    out, changed = export._patch_pyproject(src)
    assert changed and tomllib.loads(out)["project"]["dependencies"] == ["pf", "dlt[duckdb]>=1.4", "b"]
    assert export._patch_pyproject(out) == (out, False)
    one, _ = export._patch_pyproject('[project]\ndependencies = ["a[x]>=1", "b"]\n')
    assert tomllib.loads(one)["project"]["dependencies"] == ["pf", "a[x]>=1", "b"]
