from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(RuntimeError):
    pass


def _run(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "command failed").strip()
        raise GitError(f"{' '.join(args)}: {msg}")


def sync_samples_repo(repo_url: str, ref: str, dest: Path) -> None:
    dest = dest.expanduser().resolve()
    git_dir = dest / ".git"
    try:
        if git_dir.is_dir():
            _run(["git", "-C", str(dest), "fetch", "--all", "--tags"])
            _run(["git", "-C", str(dest), "checkout", ref])
            br = subprocess.run(
                ["git", "-C", str(dest), "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            if br.returncode == 0 and br.stdout.strip() not in ("HEAD", ""):
                _run(["git", "-C", str(dest), "pull", "--ff-only"])
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            _run(["git", "clone", repo_url, str(dest)])
            _run(["git", "-C", str(dest), "checkout", ref])
    except FileNotFoundError as e:
        raise GitError("git executable not found; install Git and retry.") from e
