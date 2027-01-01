"""The RAG's corpus and chunks: nothing it may never read, every document dated, and
chunks that keep what the author wrote, cut where the author cut it."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from trading_india import catalog
from trading_india_ds.rag import chunking, corpus
from trading_india_ds.rag.corpus import Document


@pytest.fixture(scope="module")
def docs() -> list[Document]:
    return corpus.load(mode="synthetic")


def test_the_corpus_never_holds_what_the_module_never_reads(docs):
    assert docs
    for d in docs:
        path = catalog.REPO_ROOT / d.path
        assert not corpus.denied(path), d.path
        assert not d.path.endswith(("ledger.jsonl", "holdout.yaml", ".duckdb", ".env", "secrets.toml"))
        assert "/data/" not in f"/{d.path}" or d.path.startswith("vendor/") or \
            "/data-science/vendor/" in d.path, d.path


def test_the_deny_list_is_the_modules_own_and_catches_every_spelling():
    assert "research/*/holdout.yaml" in corpus.never_reads()
    project = catalog.PROJECT_DIR
    for p in ("research/synthetic/ledger.jsonl", "research/yahoo/holdout.yaml",
              "data/kite/2026-12-31/holdings.json", "data/nse_bse/2026-12-31/x.json",
              "data/trading_india.duckdb", "data/reports/portfolio/review.md", ".env", "x/y/.env"):
        assert corpus.denied(project / p), p
    for p in ("research/leads/README.md", "decisions/ADR-0010-read-only-kite-broker-data.md"):
        assert not corpus.denied(project / p), p
    assert corpus.denied(catalog.REPO_ROOT / ".env")


def test_every_document_is_dated_and_comes_from_a_file_git_tracks(docs):
    tracked = set(corpus.tracked(catalog.REPO_ROOT))
    for d in docs:
        assert len(d.as_of) == 20 and d.as_of.endswith("Z"), d.as_of
        assert d.path in tracked or d.path.startswith("vendor/") or "/data-science/vendor/" in d.path
    assert len({d.doc_id for d in docs}) == len(docs)


def test_a_research_card_splits_into_its_pre_registration_and_its_results(docs):
    cards = [d for d in docs if d.source == "research"]
    knowledge = [d for d in cards if d.scope == "knowledge"]
    results = [d for d in cards if d.scope == "results"]
    assert knowledge and len(knowledge) == len(results)
    for d in knowledge:
        assert "## Results" not in d.text and "Outcome:" not in d.text
        assert "Pre-registered criteria" in d.text
    for d in results:
        assert d.text.startswith("## Results") and d.doc_id.endswith("#results")
        assert d.first_line > 1 and d.synthetic
    assert {d.scope for d in docs if d.source == "state"} <= {"results"}


def test_optional_sources_come_only_when_asked_for(docs):
    assert not any(d.source == "mentor" for d in docs)
    with pytest.raises(ValueError):
        corpus.load(include=("ledger",))


def _git(repo: Path, *args: str, when: str | None = None) -> None:
    env = {**os.environ, "GIT_AUTHOR_DATE": when or "", "GIT_COMMITTER_DATE": when or ""} \
        if when else None
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)


def test_a_file_is_dated_by_its_last_commit_and_a_worktree_change_by_its_edit(tmp_path):
    _git(tmp_path, "init", "-q")
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        _git(tmp_path, "config", key, value)
    (tmp_path / "a.md").write_text("one\n")
    (tmp_path / "b.md").write_text("one\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "first", when="2026-01-02T10:00:00+05:30")
    (tmp_path / "b.md").write_text("two\n")
    _git(tmp_path, "commit", "-q", "-am", "second", when="2026-03-04T12:00:00+00:00")
    (tmp_path / "a.md").write_text("edited, not committed\n")
    os.utime(tmp_path / "a.md", (1_798_761_600, 1_798_761_600))        # 2027-01-01T00:00:00Z
    dates = corpus.last_changed(tmp_path, ["a.md", "b.md"])
    assert dates["b.md"] == "2026-03-04T12:00:00Z"
    assert dates["a.md"] == "2027-01-01T00:00:00Z"          # after every commit: no past query sees it
    assert corpus.last_changed(tmp_path, ["a.md", "b.md"]) == dates     # and it holds still


def test_a_query_date_means_the_end_of_that_day():
    assert corpus.as_of_bound("2026-12-26") == "2026-12-26T23:59:59Z"
    assert corpus.as_of_bound("2026-12-26T10:00:00+05:30") == "2026-12-26T04:30:00Z"
    assert corpus.as_of_bound(None) is None


def _doc(text: str, path: str = "docs/x.md") -> Document:
    return Document("docs:" + path, "docs", path, "Title", text, "2026-12-01T00:00:00Z")


def test_chunks_follow_headings_keep_every_word_and_cite_their_line():
    para = " ".join(f"Sentence {i} explains one part of the rule in plain words." for i in range(40))
    intro = "An introduction long enough to be a chunk of its own, well past the minimum size a " \
            "chunk may have before it joins a neighbour."
    text = f"# Title\n\n{intro}\n\n## Costs\n\n{para}\n\n## Rules\n\n### Entry\n\nBuy at the next open.\n"
    chunks = chunking.chunk(_doc(text))
    assert all(len(c.text) <= chunking.MAX_CHARS + chunking.MIN_CHARS for c in chunks)
    joined = " ".join(c.text for c in chunks)
    for i in range(40):
        assert f"Sentence {i} explains" in joined
    costs = [c for c in chunks if c.heading == "Costs"]
    assert len(costs) > 1
    assert costs[0].line == 7 and costs[0].citation == "docs/x.md:7"     # its paragraph's line
    # consecutive chunks of one section overlap by whole sentences, under OVERLAP characters
    tail = costs[0].text.rsplit(". ", 1)[-1]
    assert tail.rstrip(".") in costs[1].text[:chunking.OVERLAP + 10]
    entry = chunks[-1]
    assert "Buy at the next open." in entry.text and "Entry" in entry.text
    assert entry.context.startswith("Title › ")


def test_a_long_table_splits_between_rows_and_repeats_its_header():
    rows = "\n".join(f"| s{i} | a strategy row with enough words to take some room |" for i in range(40))
    chunks = chunking.chunk(_doc(f"# T\n\n| id | what |\n|---|---|\n{rows}\n"))
    tables = [c for c in chunks if "| id | what |" in c.text]
    assert len(tables) > 1
    assert all(c.text.splitlines()[:2] == ["| id | what |", "|---|---|"] for c in tables)
    assert sum(c.text.count("| s") for c in tables) == 40


def test_a_code_fence_stays_whole_and_markup_noise_goes():
    text = ("# T\n\n[![badge](https://img.shields.io/x.svg)](https://example.com) "
            "See [the rules](docs/rules.md) and <sub>this</sub>.\n\n"
            "```python\nx = 1\n\ny = 2\n```\n")
    [c] = chunking.chunk(_doc(text))
    assert "https://" not in c.text and "<sub>" not in c.text and "the rules" in c.text
    assert "```python\nx = 1\n\ny = 2\n```" in c.text


def test_a_short_section_joins_the_chunk_before_it_under_its_own_label():
    body = "The rule is stated here in a paragraph long enough to be a chunk of its own. " * 2
    chunks = chunking.chunk(_doc(f"# Title\n\n## Rules\n\n{body}\n\n## Data you need\n\n- Daily prices\n"))
    assert len(chunks) == 1
    assert "Data you need: - Daily prices" in chunks[0].text and chunks[0].heading == "Rules"


def test_an_opening_line_joins_the_section_after_it_under_that_sections_label():
    body = "The context is a paragraph long enough to be a chunk of its own, past the minimum. " * 2
    [c] = chunking.chunk(_doc(f"# Title\n\n**Status:** accepted\n\n## Context\n\n{body}\n"))
    assert c.text.startswith("**Status:** accepted\n\nContext: The context") and c.line == 3


def test_the_real_corpus_chunks_within_bounds(docs):
    chunks = chunking.chunk_all(docs)
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert max(len(c.text) for c in chunks) <= chunking.MAX_CHARS + chunking.MIN_CHARS + 100
    by_doc = {c.doc_id for c in chunks}
    assert by_doc == {d.doc_id for d in docs if d.text.strip()}


def test_a_yaml_file_is_cut_by_top_level_key_with_the_comments_above_it():
    text = ("# The policy file.\nversion: 1\n\n# ---- research ----\n# Pass bars, fixed before results.\n"
            "research:\n  pass_bar:\n    min_sharpe: 0.40\n" + "".join(
                f"  key_{i}:\n    value: {i}    # a comment long enough to take some room\n"
                for i in range(30)) + "\n# ---- pr ----\npr:\n  max_files: 10\n")
    doc = Document("rules:gate.yaml", "rules", "gate.yaml", "gate.yaml", text, "2026-12-01T00:00:00Z")
    chunks = chunking.chunk(doc)
    # the short opening section joins the next, and YAML gets no label: its key says it
    assert chunks[0].text.startswith("# The policy file.\nversion: 1\n\n# ---- research ----\n")
    assert chunks[0].heading == "research"
    research = [c for c in chunks if c.heading == "research"]
    assert len(research) > 1
    lines = text.splitlines()
    for c in chunks:
        assert c.text.splitlines()[0] == lines[c.line - 1], c.citation     # cites its own line
        assert "\n" in c.text or len(c.text) < 40                          # lines stay lines
    assert "  pass_bar:\n    min_sharpe: 0.40" in research[0].text
    # so does a short closing one, into the chunk before it
    assert chunks[-1].text.endswith("# ---- pr ----\npr:\n  max_files: 10")


def test_a_table_piece_cites_its_first_row(docs):
    rows = "\n".join(f"| s{i} | a strategy row with enough words to take some room |" for i in range(40))
    text = f"# T\n\n| id | what |\n|---|---|\n{rows}\n"
    lines = text.splitlines()
    for c in chunking.chunk(_doc(text)):
        assert lines[c.line - 1] == c.text.splitlines()[0 if c.line == 3 else 2]


def test_a_front_matter_description_leads_with_its_type_only_when_it_has_one(docs):
    skill = next(d for d in docs if d.path == ".claude/skills/stack-prs/SKILL.md")
    assert skill.text.startswith(f"{skill.title} — Keep every PR") and skill.first_line == 1
    role = next(d for d in docs if d.path.endswith("okf/roles/unit_price.md"))
    assert role.text.startswith("Role ") and " — " in role.text.splitlines()[0]
    gate = next(d for d in docs if d.path == "gate.yaml")
    assert gate.title == "gate.yaml"
