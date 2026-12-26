"""CodeRabbit review comments → GitHub issues on the org project, kept in step (CLAUDE.md rule 8).

Every review thread CodeRabbit opens on a PR becomes one issue:

- labelled `coderabbit` plus its severity;
- linked back to the comment;
- added to the org project with Status Backlog.

Each run brings the issues up to date. When CodeRabbit edits its comment, the sync rewrites
the issue. When the thread is resolved, or CodeRabbit marks the comment addressed, the sync
closes the issue and sets the project item to Done. It never reopens an issue a person
closed, and it never replies on the PR.

The issues are posted as whatifnse. `sync` refuses to post as any other account; `--dry-run`
shows what it would do as anyone.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

REPO = "Trading-Science-Hub/trading-science-tree"
PROJECT_OWNER = "Trading-Science-Hub"
PROJECT_NUMBER = 1
AUTHOR = "whatifnse"
BOTS = {"coderabbitai", "coderabbitai[bot]"}
LABEL = "coderabbit"
OPEN_STATUS, DONE_STATUS = "Backlog", "Done"
SEVERITIES = ("critical", "major", "minor", "trivial", "nitpick", "info")
COLOURS = {"critical": "b60205", "major": "d93f0b", "minor": "fbca04", "trivial": "c5def5",
           "nitpick": "c5def5", "info": "0e8a16", LABEL: "5319e7"}

MARK = re.compile(r"<!-- tst-coderabbit thread=(\S+) comment=(\d+) pr=(\d+) hash=(\w+) -->")
ADDRESSED = re.compile(r"✅\s*Addressed in commits?\b", re.I)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_TAG = re.compile(r"<[^>]+>")

Gh = Callable[..., str]


@dataclass
class Thread:
    pr: int
    pr_title: str
    thread_id: str
    resolved: bool
    outdated: bool
    path: str
    line: int | None
    comment_id: int
    url: str
    body: str


@dataclass
class Issue:
    number: int
    state: str          # OPEN or CLOSED
    url: str
    body: str


@dataclass
class Action:
    kind: str           # create, update or close
    thread: Thread
    issue: Issue | None = None
    reason: str = ""


# ---------------------------------------------------------------- reading a comment ----

def _plain(text: str) -> str:
    text = re.sub(r"[*_`]", "", _TAG.sub("", text))
    text = re.sub(r"[^\w\s.,:;()'/#+&?!\-–—]", "", text)
    return " ".join(text.split())


def clean(body: str) -> str:
    """The comment without CodeRabbit's hidden markers, its @-mentions made inert outside code."""
    parts = re.split(r"(```.*?```)", _HTML_COMMENT.sub("", body), flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(?<![\w`/])@(?=[A-Za-z0-9])", "@\u200b", parts[i])
    return re.sub(r"\n{3,}", "\n\n", "".join(parts)).strip()


def parse(body: str) -> tuple[str, list[str], str]:
    """(severity, kinds, title) of a CodeRabbit comment, in either of its header formats.

    The header line is either "Major · Functional Correctness · Quick win" or
    "_⚠️ Potential issue_ | _🟠 Major_". The title is the bold line that follows it.
    """
    lines = [x.strip() for x in _HTML_COMMENT.sub("", body).splitlines() if x.strip()]
    if not lines:
        return "", [], ""
    parts = [p for p in (_plain(x) for x in re.split(r"[·|]", lines[0])) if p]
    sev = next((w for p in parts for w in SEVERITIES if re.search(rf"\b{w}\b", p, re.I)), "")
    kinds = [p for p in parts if not (sev and re.fullmatch(rf"{sev}", p, re.I))] if sev else []
    rest = lines[1:] if sev else lines
    title = next((_plain(m.group(1)) for x in rest if (m := re.fullmatch(r"\*\*(.+?)\*\*", x))), "")
    if not title and rest:
        title = _plain(rest[0])
    title = title.rstrip(".").strip()
    if len(title) > 90:
        title = title[:87].rstrip() + "…"
    return sev.capitalize(), kinds, title


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def issue_title(t: Thread) -> str:
    sev, _, title = parse(t.body)
    title = title or f"review comment on {t.path}"
    return f"[CodeRabbit · {sev}] {title}" if sev else f"[CodeRabbit] {title}"


def issue_body(t: Thread) -> str:
    sev, kinds, _ = parse(t.body)
    where = f"`{t.path}:{t.line}`" if t.line else f"`{t.path}`"
    state = "resolved" if t.resolved else "outdated (the code moved)" if t.outdated else "open"
    rows = [("Pull request", f"#{t.pr} {t.pr_title}"), ("Where", where),
            ("Severity", sev or "not given"), ("Kind", " · ".join(kinds) or "not given"),
            ("Review comment", t.url), ("Thread", state)]
    return "\n".join([
        f"CodeRabbit raised this in its review of #{t.pr}.", "",
        "| | |", "|---|---|", *[f"| {k} | {v} |" for k, v in rows], "",
        "### What CodeRabbit said", "", clean(t.body), "", "---", "",
        "<sub>Kept in step with the review thread by `tst coderabbit sync`. It closes when the "
        "thread is resolved or CodeRabbit marks the comment addressed. Edits to this description "
        "are replaced when CodeRabbit edits its comment, so discuss in the comments below.</sub>", "",
        f"<!-- tst-coderabbit thread={t.thread_id} comment={t.comment_id} pr={t.pr} hash={_hash(t.body)} -->",
    ])


# ---------------------------------------------------------------------- the plan ----

def _done(t: Thread) -> str:
    if t.resolved:
        return "the review thread was resolved"
    if ADDRESSED.search(t.body):
        return "CodeRabbit marked the comment addressed"
    return ""


def plan(threads: list[Thread], issues: list[Issue]) -> list[Action]:
    """What to create, update or close so the issues match the review threads."""
    tracked: dict[str, tuple[Issue, str]] = {}
    for i in issues:
        if m := MARK.search(i.body):
            tracked[m.group(1)] = (i, m.group(4))
    out: list[Action] = []
    for t in threads:
        why = _done(t)
        if t.thread_id not in tracked:
            if not why:
                out.append(Action("create", t))
            continue
        issue, seen = tracked[t.thread_id]
        if issue.state != "OPEN":
            continue                      # a closed issue stays closed
        if why:
            out.append(Action("close", t, issue, why))
        elif seen != _hash(t.body):
            out.append(Action("update", t, issue, "CodeRabbit edited its comment"))
    return out


# ------------------------------------------------------------------------- GitHub ----

def runner(token: str | None = None) -> Gh:
    env = {**os.environ, **({"GH_TOKEN": token} if token else {})}

    def gh(*args: str, stdin: str | None = None) -> str:
        res = subprocess.run(["gh", *args], capture_output=True, text=True, env=env, input=stdin)
        if res.returncode:
            raise RuntimeError(f"gh {' '.join(args[:3])} failed: {res.stderr.strip()}")
        return res.stdout.strip()
    return gh


def token_for(user: str) -> str:
    """The token of a `gh` login on this machine (`gh auth login` once for that account)."""
    res = subprocess.run(["gh", "auth", "token", "--hostname", "github.com", "--user", user],
                         capture_output=True, text=True)
    if res.returncode or not res.stdout.strip():
        raise SystemExit(f"coderabbit: no gh login for {user}; run `gh auth login` as {user} "
                         "with the repo and project scopes")
    return res.stdout.strip()


_THREADS = """query($owner:String!,$name:String!,$n:Int!,$after:String){repository(owner:$owner,name:$name){
pullRequest(number:$n){title reviewThreads(first:100,after:$after){pageInfo{hasNextPage endCursor}
nodes{id isResolved isOutdated path line originalLine
comments(first:1){nodes{databaseId author{login} body url}}}}}}}"""


def fetch_threads(gh: Gh, repo: str, prs: list[int] | None = None) -> list[Thread]:
    owner, name = repo.split("/")
    if prs is None:
        prs = [int(n) for n in gh("pr", "list", "--repo", repo, "--state", "all", "--limit", "1000",
                                  "--json", "number", "--jq", ".[].number").split()]
    out: list[Thread] = []
    for n in sorted(prs):
        after = None
        while True:
            args = ["api", "graphql", "-f", f"query={_THREADS}", "-f", f"owner={owner}",
                    "-f", f"name={name}", "-F", f"n={n}"] + (["-f", f"after={after}"] if after else [])
            pr = json.loads(gh(*args))["data"]["repository"]["pullRequest"]
            page = pr["reviewThreads"]
            for t in page["nodes"]:
                first = (t["comments"]["nodes"] or [None])[0]
                if not first or (first.get("author") or {}).get("login") not in BOTS:
                    continue
                out.append(Thread(pr=n, pr_title=pr["title"], thread_id=t["id"],
                                  resolved=t["isResolved"], outdated=t["isOutdated"], path=t["path"],
                                  line=t["line"] or t["originalLine"], comment_id=first["databaseId"],
                                  url=first["url"], body=first["body"]))
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
    return out


def fetch_issues(gh: Gh, repo: str) -> list[Issue]:
    rows = json.loads(gh("issue", "list", "--repo", repo, "--label", LABEL, "--state", "all",
                         "--limit", "1000", "--json", "number,state,url,body"))
    return [Issue(r["number"], r["state"], r["url"], r["body"]) for r in rows]


class Board:
    """The org project: its Status field and the issues already on it."""

    def __init__(self, gh: Gh, owner: str, number: int):
        self.gh, self.owner, self.number = gh, owner, str(number)
        self.id = json.loads(gh("project", "view", self.number, "--owner", owner, "--format", "json"))["id"]
        fields = json.loads(gh("project", "field-list", self.number, "--owner", owner, "--format", "json"))
        status = next(f for f in fields["fields"] if f["name"] == "Status")
        self.status_id = status["id"]
        self.options = {o["name"]: o["id"] for o in status["options"]}
        items = json.loads(gh("project", "item-list", self.number, "--owner", owner, "--format", "json",
                              "--limit", "1000"))
        self.items = {i["content"].get("url"): i["id"] for i in items["items"] if i.get("content")}

    def put(self, url: str, status: str | None) -> bool:
        """Add the issue if it isn't on the board; set Status. True if it was added."""
        added = url not in self.items
        if added:
            self.items[url] = json.loads(self.gh("project", "item-add", self.number, "--owner", self.owner,
                                                 "--url", url, "--format", "json"))["id"]
        if status and (added or status == DONE_STATUS):
            self.gh("project", "item-edit", "--id", self.items[url], "--project-id", self.id,
                    "--field-id", self.status_id, "--single-select-option-id", self.options[status])
        return added


def _labels(gh: Gh, repo: str, wanted: set[str]) -> None:
    have = set(gh("label", "list", "--repo", repo, "--limit", "500", "--json", "name",
                  "--jq", ".[].name").splitlines())
    for name in sorted(wanted - have):
        key = name.split(": ")[-1]
        gh("label", "create", name, "--repo", repo, "--color", COLOURS.get(key, "ededed"),
           "--description", "From a CodeRabbit review comment" if name == LABEL else f"CodeRabbit severity: {key}")


def sync(repo: str = REPO, prs: list[int] | None = None, author: str = AUTHOR,
         owner: str = PROJECT_OWNER, project: int = PROJECT_NUMBER, dry_run: bool = False,
         gh: Gh | None = None, say: Callable[[str], None] = print) -> list[Action]:
    gh = gh or runner()
    login = gh("api", "user", "--jq", ".login")
    if not dry_run and login.lower() != author.lower():
        raise SystemExit(f"coderabbit: refusing to post as {login}. Issues from CodeRabbit comments "
                         f"come from {author} (CLAUDE.md rule 8): use --as {author}, or a {author} token")
    threads = fetch_threads(gh, repo, prs)
    issues = fetch_issues(gh, repo)
    actions = plan(threads, issues)
    say(f"coderabbit: {len(threads)} CodeRabbit thread(s), {len(issues)} tracked issue(s), "
        f"{len(actions)} change(s){' (dry run)' if dry_run else ''}")
    for a in actions:
        target = f"#{a.issue.number}" if a.issue else "new issue"
        say(f"  {a.kind:6} {target:9} PR #{a.thread.pr} {a.thread.path} — {issue_title(a.thread)}"
            + (f" ({a.reason})" if a.reason else ""))
    if dry_run:
        return actions
    sev = {f"severity: {s.lower()}" for a in actions if a.kind == "create" and (s := parse(a.thread.body)[0])}
    _labels(gh, repo, {LABEL} | sev)
    board = Board(gh, owner, project)
    for a in actions:
        if a.kind == "create":
            s = parse(a.thread.body)[0]
            url = gh("issue", "create", "--repo", repo, "--title", issue_title(a.thread), "--body-file", "-",
                     "--label", LABEL, *(["--label", f"severity: {s.lower()}"] if s else []),
                     stdin=issue_body(a.thread))
            board.put(url, OPEN_STATUS)
            issues.append(Issue(int(url.rstrip("/").rsplit("/", 1)[1]), "OPEN", url, ""))
        elif a.kind == "update":
            gh("issue", "edit", str(a.issue.number), "--repo", repo, "--title", issue_title(a.thread),
               "--body-file", "-", stdin=issue_body(a.thread))
        elif a.kind == "close":
            gh("issue", "edit", str(a.issue.number), "--repo", repo, "--body-file", "-",
               stdin=issue_body(a.thread))
            gh("issue", "close", str(a.issue.number), "--repo", repo, "--reason", "completed",
               "--comment", f"Closed by `tst coderabbit sync`: {a.reason}.")
            board.put(a.issue.url, DONE_STATUS)
    closing = {a.issue.number for a in actions if a.kind == "close"}
    for i in issues:                      # every open tracked issue is on the board
        if i.state == "OPEN" and i.number not in closing and board.put(i.url, OPEN_STATUS):
            say(f"  board  #{i.number:<8} added to project {project}")
    return actions


def main(action: str, prs: list[int] | None, as_user: str | None, dry_run: bool, repo: str,
         owner: str, project: int, author: str) -> int:
    if action != "sync":
        raise SystemExit(f"coderabbit: unknown action {action}")
    gh = runner(token_for(as_user) if as_user else None)
    try:
        sync(repo, prs or None, author, owner, project, dry_run, gh)
    except RuntimeError as e:
        print(f"coderabbit: {e}", file=sys.stderr)
        return 1
    return 0
