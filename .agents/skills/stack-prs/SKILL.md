---
name: stack-prs
description: Keep every PR at 10 files or fewer (CLAUDE.md rule 9) by splitting a bigger change into stacked PRs, each one logical unit that targets the PR below it. Use before opening a PR, when `tst pr size` or the PR report says a change is over the limit, or when asked to split a branch into a stack.
---

# Stacked PRs: at most 10 files each

**The rule.** A PR changes at most 10 files that a person writes (`gate.yaml` `pr.max_files`).
A file the repo regenerates (`gate.yaml` `paths.generated`: the agent context files, MCP
configs, `.agents/skills`, the OKF bundle, graphs, cards, `STATE.md`) rides with its source
and is not counted. A bigger change ships as a stack: PR 1 targets the base branch, PR 2
targets PR 1's branch, and so on. The PR report marks a PR over the limit BLOCK.

## 1. Measure

```bash
uv run tst pr size --base origin/main                 # committed work
uv run tst pr size --base origin/main --head WORKTREE # including uncommitted files
```

At 10 or fewer, open one PR and stop here.

## 2. Plan the split

```bash
uv run tst pr stack plan --base origin/main --prefix stack/<topic>
```

The planner splits the change in four steps:
1. **Layers, in dependency order.** Each file goes to a layer: workspace and policy,
   toolkit, group and ontology, project package, ingest, dbt (setup, staging,
   intermediate, marts, semantic, tests), science, strategies and backtest, research loop,
   portfolio, project tests, research record, decisions, agent context, CI, then docs.
2. **The largest folder that fits.** Within a layer it groups files by the largest folder
   that fits in one PR, and a test joins the module it is named after.
3. **As few PRs as the limit allows.** Folders pack into as few PRs as possible, and a PR
   never mixes layers.
4. **Regenerated files ride with their source.** CLAUDE.md carries the agent files,
   `.mcp.json` the MCP configs, the ontology the OKF bundle, and a skill its mirror. The
   graph and cards go in the last PR.

Read the plan as a reviewer would. Each PR must make sense alone: one purpose, stated in
its title, and nothing it needs sits above it. If a split cuts a feature in a bad place, it
is the change that needs reshaping. Commit the feature in smaller logical commits or move a
file, then plan again. Don't stuff an unrelated file into a PR to save a PR.

## 3. Build the branches

```bash
uv run tst pr stack build --base origin/main --head <branch> --prefix stack/<topic> \
  --bodies /tmp/stack-<topic>
```

This writes one branch per PR (`stack/<topic>/NN-<title>`), each a commit on the one below.
Nothing is checked out. Each commit carries the whatifnse co-author trailer (rule 8). The
build checks that the top branch's tree equals `<branch>`'s, so nothing is lost or added.
`--bodies` writes a starting description per PR, with the stack table and its files.

## 4. Open the PRs, bottom up

```bash
git push -u origin stack/<topic>/01-... stack/<topic>/02-... ...
gh pr create --base main                     --head stack/<topic>/01-... --body-file /tmp/stack-<topic>/01.md
gh pr create --base stack/<topic>/01-...     --head stack/<topic>/02-... --body-file /tmp/stack-<topic>/02.md
```

Expand each generated description before opening it. Say what the PR adds and why, how it
fits the layers below, what to look at, and how to verify. Keep the stack table at the top
so a reviewer can move up and down the stack. No description carries an assistant
attribution line (rule 8).

## 5. Merge, bottom up

- **Order.** Merge PR 1 first, then delete its branch. GitHub retargets PR 2 to the base
  branch only when that branch is deleted. If the repository doesn't delete head branches
  on merge, delete each one by hand or change PR 2's base yourself.
- **Merge commits, not squash.** A merge commit keeps the stack's commits, so the next PR
  shows only its own files. A squash or rebase merge writes new commits, and the next PR
  shows the lower PR's files again until its branch is rebased onto the base.
- **A change asked for low in the stack:** make it on that PR's branch, then rebase the
  branches above it with `git rebase --update-refs`.
- **Never** merge a higher PR into a lower one.

## Notes

- **Brand-new projects.** The bottom PRs of a new project can't pass every check on their
  own: the pipeline needs all its layers. Say so in those PRs. CI on the top PR checks the
  whole change.
- **Counting.** `pr.count_generated: true` in `gate.yaml` counts regenerated files too.
  Changing it is a maintainer decision.
