"""The publisher must not depend on the host having a git identity."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_DASH_DIR = Path(__file__).resolve().parent.parent / "Dashboard"
if str(_DASH_DIR) not in sys.path:
    sys.path.insert(0, str(_DASH_DIR))

import publish_snapshot  # noqa: E402


def test_publish_works_without_configured_git_identity(monkeypatch, tmp_path: Path) -> None:
    """Live failure: ``git commit-tree ... failed: Author identity unknown``."""
    git = publish_snapshot._git_executable()
    repo, remote = tmp_path / "repo", tmp_path / "remote.git"
    subprocess.run([git, "init", "-q", str(repo)], check=True)
    subprocess.run([git, "init", "-q", "--bare", str(remote)], check=True)
    # Stop git from guessing an identity from the OS account.
    subprocess.run([git, "-C", str(repo), "config", "user.useConfigOnly", "true"], check=True)
    monkeypatch.setitem(publish_snapshot._GIT_ENV, "GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setitem(publish_snapshot._GIT_ENV, "GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delitem(publish_snapshot._GIT_ENV, "EMAIL", raising=False)
    monkeypatch.setattr(publish_snapshot, "REPO_ROOT", repo)
    monkeypatch.setattr(publish_snapshot, "export", lambda _db, out: out.write_text("{}", encoding="utf-8"))

    sha = publish_snapshot.publish(remote=str(remote))

    published = subprocess.run(
        [git, "-C", str(remote), "rev-parse", publish_snapshot.BRANCH],
        check=True, capture_output=True, text=True,
    )
    assert published.stdout.strip() == sha
