"""`tst coderabbit sync`: CodeRabbit review comments become issues on the project, as whatifnse."""

import json

import pytest
from tst import coderabbit as cr

NEW = """<!-- coderabbit-ai-generated:v1 -->

**<picture><img src="https://x/major-16.svg" alt=""></picture> Major** · **Functional Correctness** · **Quick win**

**Include the workspace packages before declaring them as dependencies.**

A fresh clone cannot complete `uv sync`; ask @coderabbitai or @someone.

```python
@pytest.fixture
def f(): ...
```
<!-- consolidated_sites_start -->
"""
OLD = "_⚠️ Potential issue_ | _🟠 Major_\n\n**Guard the empty frame.**\n\nIt raises on no rows."


def _thread(tid="T1", body=NEW, resolved=False, pr=1):
    return cr.Thread(pr=pr, pr_title="[01/34] workspace", thread_id=tid, resolved=resolved,
                     outdated=False, path="pyproject.toml", line=23, comment_id=11,
                     url="https://github.com/o/r/pull/1#discussion_r11", body=body)


def test_parse_reads_both_header_formats():
    assert cr.parse(NEW) == ("Major", ["Functional Correctness", "Quick win"],
                             "Include the workspace packages before declaring them as dependencies")
    assert cr.parse(OLD) == ("Major", ["Potential issue"], "Guard the empty frame")


def test_issue_body_links_back_and_mentions_nobody():
    body = cr.issue_body(_thread())
    assert "#1" in body and "pull/1#discussion_r11" in body and "`pyproject.toml:23`" in body
    assert "coderabbit-ai-generated" not in body and "consolidated_sites" not in body
    assert "@coderabbitai" not in body and "@someone" not in body      # inert outside code
    assert "@pytest.fixture" in body                                   # code is left alone
    assert cr.MARK.search(body).group(1) == "T1"


def test_plan_creates_updates_closes_and_never_reopens():
    t_new, t_done, t_edit, t_fixed, t_closed = (
        _thread("new"), _thread("done", resolved=True), _thread("edit", body=NEW + "\nMore."),
        _thread("fixed", body=NEW + "\n✅ Addressed in commits abc to def"), _thread("closed"))
    tracked = [cr.Issue(n, state, f"u{n}", cr.issue_body(_thread(tid)))
               for n, tid, state in [(2, "done", "OPEN"), (3, "edit", "OPEN"), (4, "fixed", "OPEN"),
                                     (5, "closed", "CLOSED")]]
    acts = {a.thread.thread_id: a for a in cr.plan([t_new, t_done, t_edit, t_fixed, t_closed,
                                                    _thread("resolved-untracked", resolved=True)], tracked)}
    assert {k: a.kind for k, a in acts.items()} == {"new": "create", "done": "close", "edit": "update",
                                                    "fixed": "close"}
    assert acts["fixed"].reason == "CodeRabbit marked the comment addressed"


class FakeGh:
    """Answers the gh calls the sync makes and records the ones that write."""

    def __init__(self, login="whatifnse", issues=(), labels="bug", board=()):
        self.login, self.issues, self.writes = login, list(issues), []
        self.labels, self.board = labels, [{"id": f"I{i}", "content": {"url": u}} for i, u in enumerate(board)]

    def __call__(self, *a, stdin=None):
        if a[:2] == ("api", "user"):
            return self.login
        if a[:2] == ("pr", "list"):
            return "1"
        if a[:2] == ("api", "graphql"):
            node = {"id": "T1", "isResolved": False, "isOutdated": False, "path": "pyproject.toml",
                    "line": 23, "originalLine": 23,
                    "comments": {"nodes": [{"databaseId": 11, "author": {"login": "coderabbitai"},
                                            "body": NEW, "url": "https://x/pull/1#discussion_r11"}]}}
            human = {**node, "id": "T2", "comments": {"nodes": [{**node["comments"]["nodes"][0],
                                                                 "author": {"login": "PackMaaan"}}]}}
            return json.dumps({"data": {"repository": {"pullRequest": {"title": "[01/34] workspace",
                   "reviewThreads": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                     "nodes": [node, human]}}}}})
        if a[:2] == ("issue", "list"):
            return json.dumps(self.issues)
        if a[:2] == ("label", "list"):
            return self.labels
        if a[:2] == ("project", "view"):
            return json.dumps({"id": "P1"})
        if a[:2] == ("project", "field-list"):
            return json.dumps({"fields": [{"id": "F1", "name": "Status",
                                           "options": [{"id": "o-back", "name": "Backlog"},
                                                       {"id": "o-done", "name": "Done"}]}]})
        if a[:2] == ("project", "item-list"):
            return json.dumps({"items": self.board})
        self.writes.append(a)
        if a[:2] == ("issue", "create"):
            return "https://github.com/o/r/issues/40"
        if a[:2] == ("project", "item-add"):
            return json.dumps({"id": "I40"})
        return ""


def test_sync_refuses_any_account_but_whatifnse():
    gh = FakeGh(login="PackMaaan")
    with pytest.raises(SystemExit, match="refusing to post as PackMaaan"):
        cr.sync("o/r", gh=gh, say=lambda _: None)
    assert gh.writes == []
    assert [a.kind for a in cr.sync("o/r", dry_run=True, gh=gh, say=lambda _: None)] == ["create"]
    assert gh.writes == []                                             # a dry run posts nothing


def test_sync_opens_the_issue_and_puts_it_on_the_board():
    gh = FakeGh()
    acts = cr.sync("o/r", gh=gh, say=lambda _: None)
    assert [a.thread.thread_id for a in acts] == ["T1"]                # PackMaaan's own thread is skipped
    kinds = [w[:2] for w in gh.writes]
    assert kinds == [("label", "create"), ("label", "create"), ("issue", "create"),
                     ("project", "item-add"), ("project", "item-edit")]
    create = gh.writes[2]
    assert "[CodeRabbit · Major] Include the workspace packages before declaring them as dependencies" in create
    assert {"coderabbit", "severity: major"} <= set(create)
    assert "o-back" in gh.writes[4]                                    # Status: Backlog
    # a second run sees the issue and changes nothing
    tracked = [{"number": 40, "state": "OPEN", "url": "https://github.com/o/r/issues/40",
                "body": cr.issue_body(acts[0].thread)}]
    again = FakeGh(issues=tracked, labels="coderabbit\nseverity: major", board=[tracked[0]["url"]])
    assert cr.sync("o/r", gh=again, say=lambda _: None) == [] and again.writes == []
    # an open issue someone took off the board goes back on, as Backlog
    off = FakeGh(issues=tracked, labels="coderabbit")
    cr.sync("o/r", gh=off, say=lambda _: None)
    assert [w[:2] for w in off.writes] == [("project", "item-add"), ("project", "item-edit")]
