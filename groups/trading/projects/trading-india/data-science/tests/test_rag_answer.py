"""Answers: every sentence a cited quotation, a model's citations checked, and no model
called when the record has no answer. No test reaches a network: the generators are fakes."""

from __future__ import annotations

import io
import json
import re
import sys
import types

import pytest
from trading_india_ds.rag import answer

PR_QUESTION = "How many files may a pull request change?"
_CITED = re.compile(r"(.+?) \[(\d+)\](?:\s|$)")


def test_an_extractive_answer_quotes_its_sources_and_numbers_them_in_order(small):
    r = small.retrieve(PR_QUESTION, k=4)
    a = answer.extractive(r, small.index)
    assert not a.abstained and a.generator == "extractive" and a.sources
    pairs = _CITED.findall(a.text)
    assert pairs and "".join(f"{s} [{n}] " for s, n in pairs).strip() == a.text
    for sentence, n in pairs:
        assert 1 <= int(n) <= len(a.sources)
        assert sentence in a.sources[int(n) - 1].text
    hit_order = [h.chunk.chunk_id for h in r.hits]
    assert [c.chunk_id for c in a.sources] == sorted((c.chunk_id for c in a.sources), key=hit_order.index)
    assert "ten files" in a.text.lower()


def test_an_abstention_says_so_with_its_date_and_lists_the_closest_passages(small):
    r = small.retrieve("How does Recce compare a change with a base build?", as_of="2026-12-26")
    a = answer.extractive(r, small.index)
    assert a.abstained and "does not answer this as of 2026-12-26" in a.text
    assert 0 < len(a.sources) <= 3
    assert answer.render(a).splitlines()[2] == "Closest passages:"


def _fake(monkeypatch, reply):
    calls = []

    def complete(generator, system, user):
        calls.append((generator, system, user))
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(answer, "complete", complete)
    return calls


def test_a_generated_answer_keeps_only_citations_to_excerpts_it_was_given(small, monkeypatch):
    r = small.retrieve(PR_QUESTION, k=4)
    calls = _fake(monkeypatch, "At most ten files [2]. A bigger change is a stack [7].")
    a = answer.generate(r, small.index, "claude")
    [(generator, system, user)] = calls
    assert generator == "claude" and system == answer.SYSTEM and "Never recommend placing" in system
    assert user.startswith(f"Question: {PR_QUESTION}") and "[4] " in user and "[5] " not in user
    assert a.text == "At most ten files [1]. A bigger change is a stack."
    assert a.sources == [r.hits[1].chunk] and not a.abstained
    assert a.notes == ["removed citations to excerpts that were never given: [7]"]


@pytest.mark.parametrize(("reply", "note"), [
    ("Ten files, as the rules say.", "cited no excerpt"),
    (ConnectionError("no route"), "unavailable (ConnectionError)"),
])
def test_an_uncited_or_failed_generation_falls_back_to_the_extractive_answer(small, monkeypatch,
                                                                             reply, note):
    r = small.retrieve(PR_QUESTION, k=4)
    _fake(monkeypatch, reply)
    a = answer.generate(r, small.index, "ollama:llama3.2")
    assert a.generator == "extractive" and a.text == answer.extractive(r, small.index).text
    assert any(note in n for n in a.notes)


def test_a_model_that_finds_nothing_abstains(small, monkeypatch):
    _fake(monkeypatch, answer.NOT_IN_RECORD)
    a = answer.generate(small.retrieve(PR_QUESTION, k=4), small.index, "claude")
    assert a.abstained and a.notes == ["claude found no answer in the excerpts"]


def test_no_model_is_called_when_retrieval_abstains(small, monkeypatch):
    calls = _fake(monkeypatch, "should never be asked [1]")
    r = small.retrieve("What is the capital of France?")
    a = answer.generate(r, small.index, "claude")
    assert r.abstained and a.abstained and calls == []


def test_the_claude_call_uses_the_desks_model_with_fallbacks_and_checks_refusals(monkeypatch):
    seen = {}

    class Messages:
        def __init__(self, stop_reason):
            self.stop_reason = stop_reason

        def create(self, **kwargs):
            seen.update(kwargs)
            return types.SimpleNamespace(
                stop_reason=self.stop_reason, stop_details=types.SimpleNamespace(category="cyber"),
                content=[types.SimpleNamespace(type="thinking", thinking=""),
                         types.SimpleNamespace(type="text", text=" Ten files [1]. ")])

    def module(stop_reason):
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=Messages(stop_reason)))
        return types.SimpleNamespace(Anthropic=lambda: client)

    monkeypatch.setitem(sys.modules, "anthropic", module("end_turn"))
    assert answer.complete("claude", "system", "user") == "Ten files [1]."
    assert seen["model"] == "claude-opus-5-5" and seen["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen["betas"]
    assert seen["system"] == "system" and seen["messages"] == [{"role": "user", "content": "user"}]
    monkeypatch.setitem(sys.modules, "anthropic", module("refusal"))
    with pytest.raises(RuntimeError, match="declined: cyber"):
        answer.complete("claude", "system", "user")


def test_the_ollama_call_goes_to_the_local_server_at_temperature_zero(monkeypatch):
    seen = {}

    def urlopen(req, timeout):
        seen["url"], seen["body"] = req.full_url, json.loads(req.data)
        return io.BytesIO(json.dumps({"message": {"content": "Ten files [1]."}}).encode())

    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9999/")
    monkeypatch.setattr(answer.urllib.request, "urlopen", urlopen)
    assert answer.complete("ollama:qwen3", "system", "user") == "Ten files [1]."
    assert seen["url"] == "http://127.0.0.1:9999/api/chat"
    assert seen["body"]["model"] == "qwen3" and seen["body"]["options"] == {"temperature": 0}
    with pytest.raises(ValueError):
        answer.complete("gpt", "system", "user")


def test_a_synthetic_source_is_flagged_and_the_trace_can_be_shown(small):
    r = small.retrieve("What deflated Sharpe did high52 reach at V5?", k=3, scope="results")
    a = answer.extractive(r, small.index)
    out = answer.render(a, trace=True)
    assert a.synthetic and "· synthetic data" in out and "synthetic data mode" in out
    assert "\nTrace:\n  filter: scope=results" in out


def test_an_answer_quotes_whole_sentences_items_and_stanzas():
    prose = ("Weights are decided at the close of t and traded at the open of\n"
             "t+1, so the overnight return goes to the previous weights. A second\nsentence.")
    assert answer._units(prose) == [
        ("Weights are decided at the close of t and traded at the open of t+1, so the overnight "
         "return goes to the previous weights.", False)]
    item = "- **Ingest:** dlt sources land raw prices, index levels and\n  the desk's research records.\n"
    assert answer._units(item) == [("- **Ingest:** dlt sources land raw prices, index levels and "
                                    "the desk's research records.", True)]
    yaml_text = ("research:\n  # Pre-registered, and copied\n  # into every card.\n  pass_bar:   # V1\n"
                 "    min_sharpe: 0.40\n    max_drawdown: 0.35\n" + "".join(
                     f"  stage_{i}:\n    min_value_{i}: 0.{i}0    # a comment that takes room\n"
                     for i in range(6)))
    units = answer._units(yaml_text, structured=True)
    # the section is too long to quote, so its stanzas are quoted one by one
    assert units[0] == ("research:", True)
    assert ("Pre-registered, and copied into every card.", False) in units
    assert ("pass_bar:   # V1\n  min_sharpe: 0.40\n  max_drawdown: 0.35", True) in units
    fenced = 'Criteria:\n\n```json\n{\n  "pass_bar": {\n    "min_sharpe": 0.4\n  }\n}\n```\n'
    assert answer._units(fenced) == [('{\n  "pass_bar": {\n    "min_sharpe": 0.4\n  }\n}', True)]


def test_rows_and_stanzas_keep_their_own_lines_in_the_answer(small):
    r = small.retrieve("What deflated Sharpe did high52 reach at V5?", k=3, scope="results")
    hits = r.hits
    hits[0].chunk = type(hits[0].chunk)(**{**hits[0].chunk.__dict__,
                                          "text": "| strategy | DSR |\n|---|---|\n| high52 deflated | 0.11 |"})
    a = answer.extractive(r, small.index)
    assert "\n| high52 deflated | 0.11 | [1]" in a.text or a.text.startswith("| high52 deflated")
