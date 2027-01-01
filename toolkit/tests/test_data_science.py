"""Every project in every group has a data-science module, and the module is what its
manifest says (docs/data-science.md)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import yaml
from tst import data_science, paths

REPO = Path(__file__).resolve().parents[2]


def test_every_project_in_every_group_has_a_data_science_module():
    assert paths.groups(), "no group found"
    assert data_science.check() == []


def test_trading_india_ships_its_module_as_a_package_of_its_own():
    mod = importlib.import_module("trading_india_ds")
    src = REPO / "groups/trading/projects/trading-india/data-science/src/trading_india_ds"
    assert Path(mod.__file__).resolve().parent == src.resolve()


def _project(root: Path, monkeypatch, upstreams: list[dict] | None = None) -> Path:
    (root / "gate.yaml").write_text("version: 1\n")
    (root / "vendor.lock.json").write_text(json.dumps({"upstreams": upstreams or []}))
    (root / "groups" / "g").mkdir(parents=True)
    (root / "groups" / "g" / "group.yaml").write_text("group: g\n")
    pdir = root / "groups" / "g" / "projects" / "demo-us"
    pdir.mkdir(parents=True)
    (pdir / "pyproject.toml").write_text(
        '[project]\nname = "demo_us"\nversion = "0.1.0"\n\n'
        '[tool.hatch.build.targets.wheel]\npackages = ["src/demo_us"]\n')
    monkeypatch.setenv("TST_ROOT", str(root))
    paths.root.cache_clear()
    return pdir


def test_init_scaffolds_a_module_the_check_accepts_and_never_overwrites(tmp_path, monkeypatch):
    pdir = _project(tmp_path, monkeypatch)
    [problem] = data_science.check()
    assert "tst data-science init g/demo-us" in problem.message

    wrote = data_science.init("g", "demo-us")
    assert "groups/g/projects/demo-us/data-science/src/demo_us_ds/__init__.py" in wrote
    assert 'packages = ["src/demo_us", "data-science/src/demo_us_ds"]' in \
        (pdir / "pyproject.toml").read_text()
    assert data_science.check() == []

    (pdir / "data-science" / "README.md").write_text("kept\n")
    assert data_science.init("g", "demo-us") == []
    assert (pdir / "data-science" / "README.md").read_text() == "kept\n"


def test_the_check_holds_a_manifest_to_the_tree(tmp_path, monkeypatch):
    here = "groups/g/projects/demo-us/data-science/vendor/"
    pdir = _project(tmp_path, monkeypatch, upstreams=[{"name": "pinned", "path": here + "pinned"}])
    data_science.init("g", "demo-us")
    m = yaml.safe_load((pdir / "data-science" / "module.yaml").read_text())
    m["upstreams"] = ["unpinned"]
    m["never_reads"].remove("research/*/holdout.yaml")
    m["components"] = [{"name": "rag", "path": "src/demo_us_ds/rag/", "status": "active",
                        "summary": "retrieval"}]
    (pdir / "data-science" / "module.yaml").write_text(yaml.safe_dump(m))
    found = "\n".join(p.message for p in data_science.check())
    assert "'unpinned' is not pinned" in found                # declared, not in the lock
    assert "pins 'pinned' in this module" in found            # in the lock, not declared
    assert "must keep 'research/*/holdout.yaml'" in found     # the sealed hold-out stays out
    assert "active but src/demo_us_ds/rag/ does not exist" in found


def test_the_wheel_entry_is_added_once_whatever_the_pyproject_looks_like():
    add = data_science._add_wheel_package
    assert add('[project]\nname = "x"\n', "data-science/src/x_ds").endswith(
        '[tool.hatch.build.targets.wheel]\npackages = ["data-science/src/x_ds"]\n')
    once = add('[tool.hatch.build.targets.wheel]\npackages = ["src/x"]\n\n[tool.other]\n', "d/x_ds")
    assert once == '[tool.hatch.build.targets.wheel]\npackages = ["src/x", "d/x_ds"]\n\n[tool.other]\n'
    assert add(once, "d/x_ds") == once
