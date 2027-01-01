"""Throwaway origins built with the git CLI."""

import subprocess
from dataclasses import dataclass
from pathlib import Path


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@dataclass()
class Origin:
    url: str  # bare repo, the `origin` of the workspace
    source: Path  # clone that pushes to it

    def push(self, branch: str, filename: str, content: str = "x\n") -> str:
        """Commit a file on branch (created from main) and push it. Returns the commit id."""
        exists = git(self.source, "branch", "--list", branch)
        git(self.source, "checkout", "-q", *([] if exists else ["-b"]), branch)
        (self.source / filename).write_text(content)
        git(self.source, "add", "-A")
        git(self.source, "commit", "-qm", f"add {filename}")
        git(self.source, "push", "-q", "origin", branch)
        commit = git(self.source, "rev-parse", "HEAD")
        git(self.source, "checkout", "-q", "main")

        return commit


def make_origin(base: Path, name: str) -> Origin:
    """An origin <base>/origins/<name>.git with one commit on main that ignores *.cfg and cache/."""
    source = base / "sources" / name
    bare = base / "origins" / f"{name}.git"
    source.mkdir(parents=True)

    git(source, "init", "-q", "-b", "main")
    (source / ".gitignore").write_text("*.cfg\ncache/\n")
    (source / "README.md").write_text(f"# {name}\n")
    (source / "sub").mkdir()
    (source / "sub" / "tracked.txt").write_text("t\n")
    git(source, "add", "-A")
    git(source, "commit", "-qm", "initial commit")

    subprocess.run(["git", "clone", "-q", "--bare", str(source), str(bare)], check=True, capture_output=True)
    git(source, "remote", "add", "origin", str(bare))

    return Origin(str(bare), source)
