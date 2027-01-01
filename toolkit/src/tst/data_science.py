"""Every project's data-science module: where it lives, what it declares, and its check.

Each project under `groups/<group>/projects/<project>/` keeps its data science in
`data-science/`, beside the pipeline it reads (docs/data-science.md):

    data-science/
      module.yaml        the manifest this module checks
      README.md          what the module is for and how to run it
      src/<package>/     the code: an importable package named <project package>_ds
      tests/             its tests, collected by the root pytest run
      evals/             evaluation sets, for a component that has one
      vendor/<name>/     upstreams it reads, pinned in vendor.lock.json (gitignored)

The package ships in the project's wheel: the project's pyproject lists it beside the
project's own package. So it imports the same way standalone and inside data-platform,
where pf's `data_science` feature counts its modules.

`tst data-science init` scaffolds a module. It never overwrites a file. `tst
data-science check` fails when a project has no module, or when a manifest says something
the tree does not hold. The toolkit's tests run the check over the whole repository, so
a new project cannot merge without its module.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

import yaml

from tst import paths

MODULE = "data-science"
MANIFEST = "module.yaml"
STATUSES = ("planned", "active")
# What no module may read, whatever it is for: the sealed hold-out and the ledger behind
# the deflated Sharpe (rule 2), the account's own broker and market snapshots (rule 7),
# and secrets. A module adds to this list; it never drops an entry.
NEVER_READS = ("research/*/holdout.yaml", "research/*/ledger.jsonl", "data/kite/**",
               "data/nse_bse/**", "**/.env", "**/secrets.toml")


@dataclass(frozen=True)
class Problem:
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"


def module_dir(group: str, project: str) -> Path:
    return paths.project_dir(group, project) / MODULE


def project_package(group: str, project: str) -> str:
    """The project's own import name, from its pyproject (`trading_india`)."""
    meta = tomllib.loads((paths.project_dir(group, project) / "pyproject.toml").read_text(encoding="utf-8"))
    return re.sub(r"[-.]+", "_", meta["project"]["name"]).lower()


def package(group: str, project: str) -> str:
    return f"{project_package(group, project)}_ds"


def manifest(group: str, project: str) -> dict:
    return paths.load_yaml(module_dir(group, project) / MANIFEST)


def _wheel_packages(pyproject: Path) -> list[str]:
    meta = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    return (meta.get("tool", {}).get("hatch", {}).get("build", {}).get("targets", {})
            .get("wheel", {}).get("packages", []))


def _lock() -> list[dict]:
    lock = paths.root() / "vendor.lock.json"
    return json.loads(lock.read_text(encoding="utf-8"))["upstreams"] if lock.exists() else []


# ----------------------------------------------------------------- check ----
def check_project(group: str, project: str) -> list[Problem]:
    pdir = paths.project_dir(group, project)
    mdir = pdir / MODULE
    where = paths.rel(mdir)
    if not (mdir / MANIFEST).exists():
        return [Problem(where, f"no {MANIFEST}: every project has a data-science module; "
                               f"run `tst data-science init {group}/{project}`")]
    try:
        m = manifest(group, project)
    except yaml.YAMLError as e:
        return [Problem(f"{where}/{MANIFEST}", f"not YAML: {e}")]
    out: list[Problem] = []

    def bad(msg: str, at: str = MANIFEST) -> None:
        out.append(Problem(f"{where}/{at}", msg))

    if m.get("version") != 1:
        bad("`version` must be 1")
    pkg = package(group, project)
    if m.get("package") != pkg:
        bad(f"`package` must be {pkg!r}, the project's package with `_ds`")
    for key in ("purpose", "owner"):
        if not str(m.get(key) or "").strip():
            bad(f"`{key}` is empty")
    if not (mdir / "README.md").exists():
        bad("no README.md", "README.md")
    if not (mdir / "src" / pkg / "__init__.py").exists():
        bad(f"no package at src/{pkg}/__init__.py", f"src/{pkg}")
    if f"{MODULE}/src/{pkg}" not in _wheel_packages(pdir / "pyproject.toml"):
        out.append(Problem(f"{paths.rel(pdir)}/pyproject.toml",
                           f'[tool.hatch.build.targets.wheel] packages must list "{MODULE}/src/{pkg}"'))

    names = set()
    for i, c in enumerate(m.get("components") or []):
        name = (c or {}).get("name")
        if not name or name in names:
            bad(f"components[{i}] needs a unique `name`")
            continue
        names.add(name)
        if c.get("status") not in STATUSES:
            bad(f"component {name!r}: `status` must be one of {', '.join(STATUSES)}")
        if not str(c.get("summary") or "").strip():
            bad(f"component {name!r}: `summary` is empty")
        cpath = str(c.get("path") or "")
        if not cpath.startswith(f"src/{pkg}/"):
            bad(f"component {name!r}: `path` must be under src/{pkg}/")
        elif c.get("status") == "active" and not (mdir / cpath).exists():
            bad(f"component {name!r} is active but {cpath} does not exist")

    declared = set(m.get("upstreams") or [])
    pinned_here = {u["name"]: u for u in _lock() if u["path"].startswith(f"{where}/vendor/")}
    for name in sorted(declared - pinned_here.keys()):
        bad(f"upstream {name!r} is not pinned in vendor.lock.json at {where}/vendor/{name}")
    for name in sorted(pinned_here.keys() - declared):
        bad(f"vendor.lock.json pins {name!r} in this module, but `upstreams` does not list it")

    never = set(m.get("never_reads") or [])
    for pattern in NEVER_READS:
        if pattern not in never:
            bad(f"`never_reads` must keep {pattern!r}")
    return out


def check(only: list[tuple[str, str]] | None = None) -> list[Problem]:
    targets = only or [(g, p) for g in paths.groups() for p in paths.projects(g)]
    return [pr for g, p in targets for pr in check_project(g, p)]


# ------------------------------------------------------------------ init ----
def _add_wheel_package(text: str, entry: str) -> str:
    """The project's pyproject with `entry` in its hatch wheel packages, else unchanged."""
    m = re.search(r"(?ms)^\[tool\.hatch\.build\.targets\.wheel\]\s*$(.*?)(?=^\[|\Z)", text)
    if m is None:
        return text.rstrip("\n") + f'\n\n[tool.hatch.build.targets.wheel]\npackages = ["{entry}"]\n'
    body = m.group(1)
    pk = re.search(r"(?m)^packages\s*=\s*\[(.*?)\]", body, re.S)
    if pk is None:
        new_body = body.rstrip("\n") + f'\npackages = ["{entry}"]\n'
    elif f'"{entry}"' in pk.group(1):
        return text
    else:
        items = [s.strip() for s in pk.group(1).split(",") if s.strip()]
        new_body = body[:pk.start()] + "packages = [" + ", ".join([*items, f'"{entry}"']) + "]" \
            + body[pk.end():]
    return text[:m.start(1)] + new_body + text[m.end(1):]


def _manifest_text(group: str, project: str, pkg: str) -> str:
    never = "\n".join(f'  - "{p}"' for p in NEVER_READS)
    return f"""# {project}'s data-science module (docs/data-science.md). `tst data-science check`
# holds this file to the tree; keep it true.
version: 1
package: {pkg}
purpose: >-
  Data science for {project} that needs more than the pipeline's science stage.
owner: {group}
# One entry per component: name, path under src/{pkg}/, status (planned or active), summary.
components: []
# Upstreams this module reads, each pinned in vendor.lock.json at data-science/vendor/<name>.
upstreams: []
# What the module writes, all under the project's gitignored data/.
writes: []
# Never read by any component. Add to the list; never drop an entry.
never_reads:
{never}
"""


def _readme_text(project: str, pkg: str) -> str:
    return f"""# {project} — data science

This module holds {project}'s data science that goes beyond the pipeline's `science` stage.
Its package is `{pkg}`, under `src/`. `module.yaml` is its manifest. docs/data-science.md
describes the convention every project follows.

No components yet. Add one under `src/{pkg}/`, list it in `module.yaml`, and put its tests
in `tests/`.
"""


def init(group: str, project: str) -> list[str]:
    """Scaffold the project's module. Returns the paths it wrote; never overwrites a file."""
    pdir = paths.project_dir(group, project)
    mdir = pdir / MODULE
    pkg = package(group, project)
    files = {
        mdir / MANIFEST: _manifest_text(group, project, pkg),
        mdir / "README.md": _readme_text(project, pkg),
        mdir / "src" / pkg / "__init__.py": f'"""{project}\'s data-science module (see ../../module.yaml)."""\n',
    }
    wrote = []
    for path, text in files.items():
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        wrote.append(paths.rel(path))
    pyproject = pdir / "pyproject.toml"
    before = pyproject.read_text(encoding="utf-8")
    after = _add_wheel_package(before, f"{MODULE}/src/{pkg}")
    if after != before:
        pyproject.write_text(after, encoding="utf-8")
        wrote.append(paths.rel(pyproject))
    return wrote
