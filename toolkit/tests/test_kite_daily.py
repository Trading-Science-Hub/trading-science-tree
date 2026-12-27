"""The daily Kite pull keeps the account out of the open (ADR-0015, CLAUDE.md rules 1 and 7).

This repository is public, so a workflow's log and artifacts are public too. The workflow
may print statuses and counts only, keep its output only encrypted, and reach the `kite`
environment's secrets only from main. `tst kite runs` brings the encrypted results back and
unpacks nothing but snapshot and report files. Every account here is made up.
"""

from __future__ import annotations

import io
import json
import re
import tarfile
from pathlib import Path

import pytest
import yaml
from trading_india.portfolio import kite_connect as kc

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "kite-daily.yml"


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def steps() -> list[dict]:
    return workflow()["jobs"]["pull"]["steps"]


def test_it_runs_on_a_schedule_or_by_hand_only_from_main():
    wf = workflow()
    assert set(wf[True]) == {"schedule", "workflow_dispatch"}, "no pull_request or push trigger"
    assert wf["permissions"] == {"contents": "read"}
    job = wf["jobs"]["pull"]
    assert job["environment"] == "kite"
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert "github.repository ==" in job["if"], "a fork's copy of the schedule does nothing"


def test_secrets_reach_only_the_steps_that_need_them():
    wf = workflow()
    job = wf["jobs"]["pull"]
    assert "secrets." not in json.dumps(job.get("env") or {}), "no secret in the job's env"
    allowed = {"KITE_API_KEY", "KITE_ACCESS_TOKEN", "KITE_USER_ID", "KITE_ACCOUNT_SALT"}
    for s in steps():
        assert "secrets." not in (s.get("run") or ""), f"{s.get('name')}: a secret pasted into a script"
        assert "secrets." not in json.dumps(s.get("with") or {}), f"{s.get('uses')}: a secret given to an action"
        for key, value in (s.get("env") or {}).items():
            for name in re.findall(r"secrets\.([A-Z_]+)", str(value)):
                assert name in allowed, f"{s.get('name')}: reads secret {name}"
                assert key.startswith(("HAVE_", name)), f"{s.get('name')}: {key} carries {name}"
    checkout = next(s for s in steps() if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False


def test_the_build_and_the_review_print_nothing():
    build = next(s for s in steps() if s.get("id") == "build")
    lines = [ln.strip() for ln in build["run"].splitlines()]
    calls = [ln for ln in lines if "uv run tst" in ln]
    assert len(calls) == 3 and all(ln.startswith("quiet uv run tst") for ln in calls)
    assert any("tst portfolio review --warehouse" in ln for ln in calls)
    assert '"$@" >> "$log" 2>&1' in build["run"], "quiet sends output to the log file only"
    for s in steps():
        run = s.get("run") or ""
        if s.get("id") != "build":
            assert "portfolio review" not in run and "cat " not in run, f"{s.get('name')} prints the review"


def test_only_the_encrypted_archive_is_uploaded():
    uploads = [s for s in steps() if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert len(uploads) == 1
    up = uploads[0]
    assert up["with"]["path"] == "${{ steps.seal.outputs.file }}"
    assert "steps.seal.outputs.file != ''" in up["if"]
    assert up["with"]["retention-days"] <= 30
    seal = next(s for s in steps() if s.get("id") == "seal")
    assert '| age "${args[@]}" -o "$out"' in seal["run"] and "out=\"$RUNNER_TEMP/kite-$DAY.tar.gz.age\"" in seal["run"]
    assert "vars.KITE_AGE_RECIPIENT" in seal["env"]["RECIPIENTS"], "a public key, not a secret"


def archive(files: dict[str, str], link: str | None = None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if link:
            info = tarfile.TarInfo(link)
            info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tar.addfile(info)
    return buf.getvalue()


GOOD = {"kite/2026-12-24/holdings.json": '{"status": "success", "data": []}',
        "kite/2026-12-24/historical/NIFTY50.json": '{"data": {"candles": []}}',
        "kite/2026-12-24/_manifest.json": "{}",
        "report/2026-12-24.md": "# review", "report/build-2026-12-24.log": "## uv run tst run"}


def test_unpack_writes_snapshot_and_report_files_privately_and_keeps_what_is_there(tmp_path):
    k, r = tmp_path / "kite", tmp_path / "reports"
    (k / "2026-12-24").mkdir(parents=True)
    (k / "2026-12-24" / "holdings.json").write_text("mine")
    got = kc.unpack(archive(GOOD), k, r)
    assert {p.relative_to(tmp_path).as_posix() for p in got} == {
        "kite/2026-12-24/historical/NIFTY50.json", "kite/2026-12-24/_manifest.json",
        "reports/2026-12-24.md", "reports/build-2026-12-24.log"}
    assert (k / "2026-12-24" / "holdings.json").read_text() == "mine", "an MCP snapshot is never overwritten"
    assert all(p.stat().st_mode & 0o077 == 0 for p in got)


@pytest.mark.parametrize("bad", ["../escape.json", "/etc/x.json", "kite/latest/holdings.json",
                                 "kite/holdings.json", "other/2026-12-24/x.json", "report/sub/x.md",
                                 "kite/2026-12-24/../../x.json"])
def test_unpack_refuses_anything_but_snapshot_and_report_files(tmp_path, bad):
    with pytest.raises(ValueError, match="refused"):
        kc.unpack(archive({**GOOD, bad: "x"}), tmp_path / "kite", tmp_path / "reports")
    assert not any(tmp_path.rglob("*.*")), "nothing is written before the archive is checked"


def test_unpack_refuses_a_link(tmp_path):
    with pytest.raises(ValueError, match="refused"):
        kc.unpack(archive(GOOD, link="kite/2026-12-24/holdings2.json"), tmp_path / "kite", tmp_path / "r")


class Proc:
    def __init__(self, returncode=0, stdout=""):
        self.returncode, self.stdout = returncode, stdout


def test_runs_downloads_decrypts_and_unpacks(tmp_path, capsys):
    ident = tmp_path / "kite.txt"
    ident.write_text("AGE-SECRET-KEY-FAKE")
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[:3] == ["gh", "run", "list"]:
            return Proc(stdout=json.dumps([{"databaseId": 11, "conclusion": "success"},
                                           {"databaseId": 12, "conclusion": "failure"}]))
        if cmd[:3] == ["gh", "run", "download"]:
            if cmd[3] == "12":
                return Proc(returncode=1)
            d = Path(cmd[cmd.index("--dir") + 1]) / "kite-2026-12-24"
            d.mkdir(parents=True)
            (d / "kite-2026-12-24.tar.gz.age").write_bytes(b"sealed")
            return Proc()
        if cmd[0] == "age":
            assert cmd[1:4] == ["-d", "-i", str(ident)]
            return Proc(stdout=archive(GOOD))
        raise AssertionError(cmd)

    code = kc.runs(limit=2, repo="o/r", identity=ident, kite_root=tmp_path / "kite",
                   report_root=tmp_path / "reports", run=run)
    assert code == 0
    assert (tmp_path / "kite" / "2026-12-24" / "holdings.json").exists()
    assert (tmp_path / "reports" / "2026-12-24.md").exists()
    assert all("--repo" in c for c in calls if c[0] == "gh")
    out = capsys.readouterr().out
    assert "run 11: kite-2026-12-24, 5 new file(s)" in out and "run 12 (failure): no archive" in out


def test_runs_needs_the_age_identity(tmp_path):
    assert kc.runs(identity=tmp_path / "missing.txt", run=lambda *a, **k: pytest.fail("no gh call")) == 2


def test_login_push_sets_the_public_key_as_a_variable(tmp_path, monkeypatch):
    f = tmp_path / "secrets.toml"
    f.write_text('[kite]\napi_key = "key"\napi_secret = "secret"\nage_recipient = "age1fake"\n')
    secrets, variables = [], []
    monkeypatch.setattr(kc, "gh_secret", lambda name, value, repo=None: secrets.append(name))
    monkeypatch.setattr(kc, "gh_variable", lambda name, value, repo=None: variables.append((name, value)))
    monkeypatch.setenv("KITE_ACCOUNT_SALT", "fixed-salt")
    ok = json.dumps({"status": "success", "data": {"access_token": "t", "user_id": "ZZ9999"}}).encode()
    code = kc.login(f, push=True, paste=True, browser=False, transport=lambda *a: (200, ok),
                    ask=lambda prompt: "http://127.0.0.1:5010/?status=success&request_token=rt")
    assert code == 0
    assert variables == [("KITE_AGE_RECIPIENT", "age1fake")]
    assert "KITE_AGE_RECIPIENT" not in secrets and "KITE_API_SECRET" not in secrets
