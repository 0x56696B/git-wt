"""Shared helpers of the workspace commands: init, task and review."""

import logging
import os
import re
import subprocess
from pathlib import Path

from result import Err, Ok, Result

# scheme://... or the scp-like host:path
_REMOTE_URL = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://.+|[^/:]+:.+")
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

# Inherited from a hook or an alias, these would send `git -C <repo>` to another repository
_REPO_ENV = frozenset(
    ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE"),
)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def validate_slug(slug: str) -> bool:
    return _SLUG.fullmatch(slug) is not None


def dash(branch: str) -> str:
    """Worktree folder name of a branch."""
    return branch.replace("/", "-")


def is_remote_url(value: str) -> bool:
    """`scheme://…` or the scp-like `host:path`. A local path is not one."""
    return _REMOTE_URL.fullmatch(value) is not None


def is_git_url(value: str, current_working_dir: str) -> bool:
    if value.startswith("-"):
        return False

    return is_remote_url(value) or value.startswith(("/", "./", "../", "~/")) or os.path.isdir(os.path.join(current_working_dir, value))


def normalize_url(url: str, current_working_dir: str) -> str:
    """Make a local path absolute, so the stored origin works from every folder."""
    if is_remote_url(url):
        return url

    return os.path.normpath(os.path.join(current_working_dir, os.path.expanduser(url)))


def repo_name(url: str) -> str:
    """Last part of the URL without `.git`; empty when the URL gives no usable folder name."""
    name = re.split(r"[/:]", url.rstrip("/"))[-1].removesuffix(".git")

    return "" if name in (".", "..") else name


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    logging.getLogger(__name__).debug("Running git; repo=%s, args=%s", repo, args)

    env = {key: value for key, value in os.environ.items() if key not in _REPO_ENV}
    env["GIT_TERMINAL_PROMPT"] = "0"

    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
    )


def git_error(process: subprocess.CompletedProcess[str]) -> str:
    return process.stderr.strip() or process.stdout.strip() or f"git exited with {process.returncode}"


def _git_value(repo: Path, *args: str) -> str | None:
    process = run_git(repo, *args)

    return process.stdout.strip() or None if process.returncode == 0 else None


def is_bare_repo(path: Path) -> bool:
    # --git-dir=. stops git from finding a repository above path
    return _git_value(path, "--git-dir=.", "rev-parse", "--is-bare-repository") == "true"


def default_branch(bare: Path) -> str | None:
    return _git_value(bare, "symbolic-ref", "--short", "HEAD")


def current_branch(worktree: Path) -> str | None:
    return _git_value(worktree, "branch", "--show-current")


def origin_url(bare: Path) -> str | None:
    return _git_value(bare, "config", "--get", "remote.origin.url")


def origin_has_branch(bare: Path, branch: str) -> Result[bool, str]:
    # The full ref name: a bare branch name also matches `refs/heads/<other>/<branch>`
    process = run_git(bare, "ls-remote", "--exit-code", "--heads", "origin", f"refs/heads/{branch}")
    match process.returncode:
        case 0:
            return Ok(True)
        case 2:
            return Ok(False)
        case _:
            return Err(git_error(process))


def local_branch_exists(bare: Path, branch: str) -> bool:
    return run_git(bare, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0


def list_worktrees(bare: Path) -> Result[dict[str, str | None], str]:
    """Map the real path of every registered worktree to its branch (None when detached or bare)."""
    process = run_git(bare, "worktree", "list", "--porcelain")
    if process.returncode != 0:
        return Err(git_error(process))

    worktrees: dict[str, str | None] = {}
    path = ""
    for line in process.stdout.splitlines():
        key, _, value = line.partition(" ")
        if key == "worktree":
            path = os.path.realpath(value)
            worktrees[path] = None
        elif key == "branch":
            worktrees[path] = value.removeprefix("refs/heads/")

    return Ok(worktrees)


def fast_forward(worktree: Path, branch: str) -> Result[None, str]:
    # The full ref: a tag with the same name would win over the branch
    process = run_git(worktree, "pull", "--ff-only", "--no-rebase", "--no-autostash", "origin", f"refs/heads/{branch}")
    if process.returncode != 0:
        return Err(git_error(process))

    return Ok(None)


def is_workspace(path: Path) -> bool:
    return (path / "repos").is_dir() and (path / "main").is_dir()


def find_root(start: Path) -> Path | None:
    """Nearest workspace root at or above start."""
    resolved = start.resolve()

    return next((path for path in (resolved, *resolved.parents) if is_workspace(path)), None)


def resolve_root(root: Path | None, current_working_dir: str) -> Result[Path, str]:
    if root is None:
        found = find_root(Path(current_working_dir))
        if found is None:
            return Err(f"no workspace (a folder with repos/ and main/) at or above {current_working_dir}")

        return Ok(found)

    resolved = Path(current_working_dir, root.expanduser()).resolve()
    if not is_workspace(resolved):
        return Err(f"{resolved} is not a workspace (it needs repos/ and main/)")

    return Ok(resolved)


def is_workspace_repo(root: Path, name: str) -> bool:
    # Compared with the listing: the file system of macOS ignores the case, git paths do not
    return name in os.listdir(root / "repos") and is_bare_repo(root / "repos" / name)


def list_repos(root: Path) -> Result[list[str], str]:
    """Every bare repo of the workspace in name order. A broken entry is an error."""
    names: list[str] = []
    broken: list[str] = []

    for entry in sorted((root / "repos").iterdir()):
        # An empty folder is a failed clone and counts as absent
        if entry.is_dir() and not any(entry.iterdir()):
            continue

        if is_bare_repo(entry):
            names.append(entry.name)
        elif not entry.name.startswith("."):
            broken.append(entry.name)

    if broken:
        return Err(f"not a bare repo in {root / 'repos'}: {', '.join(broken)}")

    if not names:
        return Err(f"no repos in {root / 'repos'}")

    return Ok(names)


def create_folder(root: Path, name: str, unique_prefix: str | None) -> Result[Path, str]:
    """
    Create the task or review folder root/name, which is always a real folder.

    Another folder that starts with unique_prefix (the same ticket or PR number) is refused.
    """
    if unique_prefix:
        for entry in sorted(root.iterdir()):
            if entry.name != name and entry.name.startswith(unique_prefix) and entry.is_dir():
                return Err(f"{entry} already exists for this number")

    folder = root / name
    if folder.is_symlink():
        return Err(f"{folder} is a link; the folder must be a real folder")

    try:
        folder.mkdir(exist_ok=True)
    except OSError as e:
        return Err(f"cannot create {folder}: {e}")

    return Ok(folder)


def is_real_entry(path: Path) -> bool:
    """A file or folder that a link must never replace."""
    return path.exists() and not path.is_symlink()


def set_link(link: Path, target: str) -> Result[bool, str]:
    """Point link at target. Only a symlink is ever replaced. Ok(True) when the link changed."""
    if is_real_entry(link):
        return Err(f"{link} is a real file or folder; it is not replaced")

    if link.is_symlink():
        if os.readlink(link) == target:
            return Ok(False)

        link.unlink()

    link.symlink_to(target)

    return Ok(True)


def verify_link(link: Path, target: str, branch: str) -> Result[str, str]:
    """Check the link and the branch behind it. Returns the short HEAD and subject."""
    if not link.is_symlink() or os.readlink(link) != target:
        return Err(f"{link} does not link to {target}")

    actual = current_branch(link)
    if actual != branch:
        return Err(f"{link} is on {actual or 'no branch'}, not {branch}")

    head = _git_value(link, "log", "-1", "--format=%h %s")
    if head is None:
        return Err(f"cannot read HEAD of {link}")

    return Ok(head)
