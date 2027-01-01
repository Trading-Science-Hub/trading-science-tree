"""`tst vendor fetch`: every upstream lands at its pin, gitignored and read-only, and a
`sparse` entry checks out only the paths this repo reads."""

from __future__ import annotations

import subprocess
from pathlib import Path

from tst import gate, paths, vendor

REPO = Path(__file__).resolve().parents[2]


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def test_every_upstream_lives_in_a_vendor_folder_that_git_ignores_and_the_gate_guards():
    for u in vendor.load():
        parts = Path(u.path).parts
        in_module = (len(parts) == 7 and parts[0] == "groups" and parts[2] == "projects"
                     and parts[4:6] == ("data-science", "vendor"))
        assert parts[:1] == ("vendor",) or in_module, u.path
        assert Path(u.path).name == u.name, u.path
        ignored = subprocess.run(["git", "check-ignore", "-q", f"{u.path}/x"], cwd=REPO)
        assert ignored.returncode == 0, f"{u.path} is not gitignored"
        assert any(rule == "read_only" for rule, _ in gate.classify(f"{u.path}/x")), \
            f"{u.path} is not read-only in gate.yaml"


def test_a_sparse_upstream_checks_out_only_its_paths_and_widens_when_the_lock_drops_them(
        tmp_path, monkeypatch):
    up = tmp_path / "upstream"
    (up / "src" / "rag").mkdir(parents=True)
    (up / "src" / "rag" / "chunking.py").write_text("def chunk(): ...\n")
    (up / "demo").mkdir()
    (up / "demo" / "demo.mp4").write_bytes(b"\0" * 4096)
    (up / "LICENSE").write_text("MIT\n")
    _git("init", "-q", "-b", "main", cwd=up)
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        _git("config", key, value, cwd=up)
    _git("add", ".", cwd=up)
    _git("commit", "-q", "-m", "upstream", cwd=up)
    pin = _git("rev-parse", "HEAD", cwd=up).strip()

    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("TST_ROOT", str(root))
    paths.root.cache_clear()
    entry = vendor.Upstream(name="demo-rag", url=up.as_uri(),
                            path="groups/g/projects/p/data-science/vendor/demo-rag", commit=pin,
                            sparse=["/src/rag/", "/LICENSE"])
    monkeypatch.setattr(vendor, "load", lambda text=None: [entry])

    log = vendor.fetch()
    dst = root / entry.path
    assert log == [f"demo-rag: at {pin[:12]}"]
    assert (dst / "src" / "rag" / "chunking.py").exists() and (dst / "LICENSE").exists()
    assert not (dst / "demo").exists()                          # the media never lands
    assert _git("rev-parse", "HEAD", cwd=dst).strip() == pin

    entry.sparse = []
    vendor.fetch()
    assert (dst / "demo" / "demo.mp4").exists()                 # widened again, same pin
    assert _git("rev-parse", "HEAD", cwd=dst).strip() == pin
