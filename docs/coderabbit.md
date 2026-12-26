# CodeRabbit review comments → issues on the project board

CodeRabbit reviews PRs in this repository. Each review thread it opens becomes a GitHub
issue on the org project [Trading_Science_Tree](https://github.com/orgs/Trading-Science-Hub/projects/1),
so a finding outlives the PR it was raised on. `tst coderabbit sync` creates the issues and
keeps them up to date.

## Who posts what

| what | posted by |
|---|---|
| CodeRabbit's reviews and review comments | the CodeRabbit app (`coderabbitai[bot]`) |
| the issues made from them, and any reply to CodeRabbit | **whatifnse**, never another account (CLAUDE.md rule 8) |

The sync checks the account it is logged in as before it posts anything. With any login but
whatifnse it stops: `coderabbit: refusing to post as <login>`. `--dry-run` works with any login,
because it posts nothing.

## What the sync does

For every PR, open or closed, it reads the review threads that CodeRabbit started. Threads
that a person started are skipped. Then for each thread:

| the thread | the issue |
|---|---|
| new and open | **created**, as whatifnse. Title `[CodeRabbit · <severity>] <CodeRabbit's title>`; labels `coderabbit` and `severity: <severity>`; added to the project with Status **Backlog** |
| CodeRabbit edited its comment | description **rewritten** from the new text |
| resolved, or CodeRabbit marked it "✅ Addressed in commit …" | **closed** as completed, with a comment giving the reason; Status **Done** |
| already resolved when first seen | no issue |
| tracked, but the issue was closed by a person | left closed: the sync never reopens an issue |

Each issue's description holds the PR, the file and line, the severity and kind, a link to
the review comment, and CodeRabbit's text. CodeRabbit's hidden markers are removed, and
@-mentions outside code are made inert, so an issue doesn't ping anyone or address CodeRabbit
by name. A hidden marker links the issue to its thread, so re-running changes nothing that is
already current.

Any open tracked issue missing from the board is put back on it, as Backlog. Otherwise the
sync sets Status only when it adds an issue or closes one. A card someone moved to
In progress stays there.

Nitpicks and outside-the-diff notes that CodeRabbit folds into its review summary are not
threads, so they don't become issues.

## Running it

```bash
uv run tst coderabbit sync --dry-run            # what would change, with any login
uv run tst coderabbit sync --as whatifnse       # post, with whatifnse's gh login on this machine
uv run tst coderabbit sync --as whatifnse --pr 1 --pr 2   # only these PRs
```

`--as whatifnse` uses the token of whatifnse's `gh` login, so add that login once, with the
project scope:

```bash
gh auth login --hostname github.com --scopes project    # sign in as whatifnse
gh auth switch --user PackMaaan                         # optional: keep your usual account active
```

`--as` doesn't change the active account. It passes whatifnse's token to the sync only.

## In CI

The `coderabbit-issues` workflow runs the sync:
- when a review or review comment is posted, edited or removed;
- every hour, to catch threads resolved since the last review event;
- on demand.

It needs the repository secret `CODERABBIT_ISSUES_TOKEN`, a **whatifnse** token. A classic
token needs the `repo` and `project` scopes. A fine-grained one needs Issues read/write on
this repository and Projects read/write on the org. With another account's token, the sync
refuses to post and the job fails.

The hourly run uses the workflow on `main`, so it starts once this workflow is merged.
