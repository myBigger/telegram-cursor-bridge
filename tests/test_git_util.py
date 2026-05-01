import subprocess
import tempfile
from pathlib import Path

import pytest

from bridge.git_util import is_git_repo, working_tree_clean


def _git_init(root: Path) -> None:
    r = subprocess.run(["git", "init"], cwd=root, capture_output=True)
    if r.returncode != 0:
        err = (r.stderr or b"") + (r.stdout or b"")
        if b"Operation not permitted" in err:
            pytest.skip("git init blocked in this environment (e.g. sandbox hooks)")
        raise subprocess.CalledProcessError(
            r.returncode, ["git", "init"], output=r.stdout, stderr=r.stderr
        )


def test_git_clean_tmp_repo():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "r"
        root.mkdir()
        _git_init(root)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=root, check=True)
        (root / "a.txt").write_text("x")
        subprocess.run(["git", "add", "a.txt"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "m"], cwd=root, check=True, capture_output=True)
        assert is_git_repo(root)
        ok, _ = working_tree_clean(root)
        assert ok


def test_git_dirty():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "r"
        root.mkdir()
        _git_init(root)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=root, check=True)
        (root / "dirty").write_text("u")
        assert is_git_repo(root)
        ok, detail = working_tree_clean(root)
        assert not ok
        assert "dirty" in detail or detail
