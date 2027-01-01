"""`tst rag`: an index that rebuilds itself when the record or the code moves, answers as
JSON a script can read, and an evaluation that fails when a floor breaks."""

from __future__ import annotations

import json

import pytest
from trading_india_ds.rag import cli
from trading_india_ds.rag.index import Index


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The real record, indexed once into a temporary folder that `tst rag` then reads."""
    directory = tmp_path_factory.mktemp("rag") / "record"
    cli.build(directory=directory)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(cli, "index_dir", lambda include=(): directory)
        yield directory


def test_a_current_index_is_used_as_it_is(built, capsys):
    cli.load(directory=built)
    assert "rebuild" not in capsys.readouterr().err
    assert cli.main(["status"]) == 0
    assert capsys.readouterr().out.rstrip().endswith("current")


def test_a_stale_index_is_rebuilt_or_named_stale(built, capsys):
    manifest = built / "manifest.json"
    good = manifest.read_text()
    for key in ("corpus", "builder", "data_mode"):
        manifest.write_text(json.dumps({**json.loads(good), key: "something else"}))
        assert cli.main(["status"]) == 1
        assert f"stale: {key}" in capsys.readouterr().out
        stale = cli.load(directory=built, rebuild=False)
        assert stale.manifest[key] == "something else"
        assert "using it as it is" in capsys.readouterr().err
        fresh = cli.load(directory=built)
        assert fresh.manifest[key] == json.loads(good)[key]
        assert "rag: rebuilding the index" in capsys.readouterr().err
    assert cli.stale(Index.load(built), cli._wanted((), "lsa")[1]) == []


def test_ask_answers_with_citations_as_json(built, capsys):
    assert cli.main(["ask", "How many files may one pull request change?", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert not out["abstained"] and out["generator"] == "extractive" and out["sources"]
    for s in out["sources"]:
        path, line = s["citation"].rsplit(":", 1)
        assert path and int(line) >= 1 and f"[{s['n']}]" in out["answer"]
    assert out["trace"][0].startswith("filter: scope=knowledge")


def test_ask_abstains_off_the_record_and_respects_its_date(built, capsys):
    assert cli.main(["ask", "Who won the football world cup final?"]) == 0
    assert capsys.readouterr().out.startswith("The desk's record does not answer this.")
    assert cli.main(["ask", "How does Recce review a change against a base build?",
                     "--as-of", "2026-12-26", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["abstained"] and all(s["as_of"] <= "2026-12-26T23:59:59Z" for s in out["sources"])


def test_eval_check_passes_on_the_record(built, capsys, tmp_path):
    out = tmp_path / "eval.json"
    assert cli.main(["eval", "--mode", "hybrid", "--mode", "full", "--check", "--json",
                     "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert set(report["summary"]) == {"hybrid", "full"} and report["breaches"] == []
    assert json.loads(capsys.readouterr().out) == report


def test_tst_hands_rag_its_own_arguments(capsys):
    from tst import cli as tst  # noqa: PLC0415
    with pytest.raises(SystemExit) as stop:
        tst.main(["rag", "--help"])
    assert stop.value.code == 0 and "usage: tst rag" in capsys.readouterr().out
