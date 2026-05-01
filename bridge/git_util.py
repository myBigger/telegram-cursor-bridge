"""Git workspace checks."""

from __future__ import annotations

import subprocess
from pathlib import Path


def is_git_repo(workspace: Path) -> bool:
    return (workspace / ".git").exists()


def working_tree_clean(workspace: Path) -> tuple[bool, str]:
    """Return (clean, porcelain_output_or_error)."""
    try:
        r = subprocess.run(
            ["git", "-C", str(workspace), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    if r.returncode != 0:
        return False, (r.stderr or r.stdout or "git failed").strip()
    out = (r.stdout or "").strip()
    if out:
        return False, out
    return True, ""
