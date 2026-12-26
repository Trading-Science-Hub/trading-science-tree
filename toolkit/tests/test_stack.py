import subprocess
from pathlib import Path

import yaml
from tst import attribution, paths, stack

REPO = Path(__file__).resolve().parents[2]
P = "groups/g/projects/p"


def _git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def _change():
    return (["pyproject.toml", "uv.lock", "gate.yaml"]
            + [f"toolkit/src/tst/m{i}.py" for i in range(8)] + ["toolkit/tests/test_m3.py"]
            + ["groups/g/ontology/extension.yaml", "groups/g/okf/classes/a.md"]
            + [f"{P}/transform/models/staging/s{i}.sql" for i in range(3)]
            + [f"{P}/transform/models/marts/m{i}.sql" for i in range(2)]
            + [f"{P}/decisions/ADR-{i:04d}.md" for i in range(11)]
            + ["CLAUDE.md", "AGENTS.md", ".claude/skills/k/SKILL.md", ".agents/skills/k/SKILL.md",
               "README.md"])


def _where(stacks, path):
    return next(s.index for s in stacks if path in s.files or path in s.riding)


def test_count_lets_regenerated_files_ride_free(mini_repo):
    sz = stack.count(["CLAUDE.md", "AGENTS.md", ".agents/skills/k/SKILL.md", "toolkit/a.py"])
    assert (len(sz.counted), len(sz.regenerated), sz.over) == (2, 2, False)
    gate_yaml = mini_repo / "gate.yaml"
    cfg = yaml.safe_load(gate_yaml.read_text())
    cfg["pr"] = {"max_files": 3, "count_generated": True}
    gate_yaml.write_text(yaml.safe_dump(cfg))
    sz = stack.count(["CLAUDE.md", "AGENTS.md", ".agents/skills/k/SKILL.md", "toolkit/a.py"])
    assert (len(sz.counted), sz.limit, sz.over) == (4, 3, True)


def test_plan_is_within_the_limit_complete_and_in_dependency_order(mini_repo):
    files = _change()
    stacks = stack.plan_files(stack.count(files))
    assert all(len(s.files) <= 10 for s in stacks)
    assert sorted(f for s in stacks for f in s.files + s.riding) == sorted(files)
    order = [s.layer for s in stacks]
    assert order.index("workspace and policy") < order.index("toolkit") < order.index("dbt staging")
    assert order.index("dbt staging") < order.index("dbt marts") < order.index("agent context")
    for s in stacks:                                                            # one layer a PR
        assert {stack.LAYERS[stack._layer(f)][0] for f in s.files} == {s.layer}
    assert _where(stacks, "toolkit/tests/test_m3.py") == _where(stacks, "toolkit/src/tst/m3.py")
    assert _where(stacks, "AGENTS.md") == _where(stacks, "CLAUDE.md")
    assert _where(stacks, ".agents/skills/k/SKILL.md") == _where(stacks, ".claude/skills/k/SKILL.md")
    assert _where(stacks, "groups/g/okf/classes/a.md") == _where(stacks, "groups/g/ontology/extension.yaml")
    decisions = [len(s.files) for s in stacks if s.layer == "decisions"]
    assert decisions == [6, 5]                                                   # balanced chunks


def test_build_makes_stacked_branches_that_add_up_to_the_head(mini_repo):
    (mini_repo / "README.md").write_text("base\n")
    _git(mini_repo, "add", "-A")
    _git(mini_repo, "commit", "-qm", "base")
    base = _git(mini_repo, "rev-parse", "HEAD")
    _git(mini_repo, "switch", "-qc", "feature")
    for f in _change():
        target = mini_repo / f
        target.parent.mkdir(parents=True, exist_ok=True)
        keep = target.read_text() if f == "gate.yaml" else ""          # the policy stays valid
        target.write_text(keep + f"# {f}\n")
    _git(mini_repo, "add", "-A")
    _git(mini_repo, "commit", "-qm", "big change")
    stacks = stack.build(base, "feature", "stack/t")
    below = base
    for s in stacks:
        assert _git(mini_repo, "rev-parse", f"{s.branch}~1") == _git(mini_repo, "rev-parse", below)
        assert len(stack.size(below, s.branch).counted) <= 10
        assert attribution.CO_AUTHOR in _git(mini_repo, "log", "-1", "--format=%B", s.branch)
        below = s.branch
    assert (_git(mini_repo, "rev-parse", f"{below}^{{tree}}")
            == _git(mini_repo, "rev-parse", "feature^{tree}"))
    assert paths.git("rev-parse", "--abbrev-ref", "HEAD").strip() == "feature"   # nothing checked out


def test_descriptions_name_the_stack_and_the_neighbours(mini_repo):
    stacks = stack.plan_files(stack.count(_change()))
    stack.name_branches(stacks, "stack/t")
    body = stack.pr_body(stacks[1], stacks, "main", "feature")
    assert f"Stack 2 of {len(stacks)}" in body and f"targets `{stacks[0].branch}`" in body
    assert stacks[2].branch in body and attribution.problems(body) == []
    top = stack.pr_body(stacks[-1], stacks, "main", "feature")
    builds_on = top.split("It builds on ", 1)[1].split(". ", 1)[0].split(", ")
    assert len(builds_on) == len(set(builds_on)) and "Nothing in the stack builds on it." in top
    table = stack.plan_markdown(stacks, "main", "feature")
    assert f"| 1 | `{stacks[0].branch}`" in table and "`main`" in table


def test_repo_policy_is_ten_files():
    cfg = yaml.safe_load((REPO / "gate.yaml").read_text())["pr"]
    assert cfg == {"max_files": 10, "count_generated": False}
