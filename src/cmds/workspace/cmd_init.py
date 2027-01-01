import os
from pathlib import Path

import pygit2 as pg
from result import Err, Ok, Result

from ...errors.clone_err import CloneErr
from ...errors.workspace_err import WorkspaceErr
from ...errors.worktree_creation_err import WorktreeCreationErr
from ...helpers.config_file import ensure_repo_entry
from ...helpers.workspace import (
    default_branch,
    find_root,
    is_bare_repo,
    is_git_url,
    is_remote_url,
    is_workspace,
    list_worktrees,
    normalize_url,
    origin_url,
    repo_name,
    set_link,
    verify_link,
)
from ...helpers.worktree_repair import guarded, repair_worktree
from ..clone.args_clone import CloneArgs
from ..clone.cmd_clone import clone_repository, create_default_worktree
from .agents_md import write_workspace_guide
from .args import InitArgs
from .report import RepoRow, Report, Status, run_rows

_SYNTAX = "git wt init <url>... [<path>]"


def run_init(args: InitArgs) -> Result[Report, WorkspaceErr]:
    urls, path = _split_words(args.words)
    match _check_urls(urls, args.current_working_dir):
        case Err(message):
            return Err(WorkspaceErr.refused(message))
        case Ok(repos):
            pass

    match _init_root(path, args.current_working_dir, repos):
        case Err(message):
            return Err(WorkspaceErr.refused(message))
        case Ok(root):
            pass

    if root.exists() and not root.is_dir():
        return Err(WorkspaceErr.refused(f"{root} is not a folder"))

    if root.is_dir() and not is_workspace(root) and any(root.iterdir()):
        return Err(WorkspaceErr.refused(f"{root} is not empty and is not a workspace (no repos/ and main/)"))

    try:
        (root / "repos").mkdir(parents=True, exist_ok=True)
        (root / "main").mkdir(exist_ok=True)
    except OSError as e:
        return Err(WorkspaceErr.refused(f"cannot create the workspace in {root}: {e}"))

    rows = [RepoRow(repo=name, path=root / "repos" / name) for name in repos]
    report = run_rows(rows, lambda row: _init_repo(root, repos[row.repo], row))
    write_workspace_guide(root)

    return Ok(report)


def _split_words(words: tuple[str, ...]) -> tuple[tuple[str, ...], str | None]:
    """URLs first. The last of several words is the workspace path when it is not a repo URL."""
    if len(words) > 1 and not is_remote_url(words[-1]):
        return words[:-1], words[-1]

    return words, None


def _check_urls(urls: tuple[str, ...], current_working_dir: str) -> Result[dict[str, str], str]:
    """Map each repo name to its URL, in argument order."""
    repos: dict[str, tuple[str, str]] = {}  # keyed by casefold: macOS folders ignore the case
    for url in urls:
        if not is_git_url(url, current_working_dir):
            return Err(f"not a git URL: {url} (usage: {_SYNTAX})")

        normalized = normalize_url(url, current_working_dir)
        name = repo_name(normalized)
        if not name:
            return Err(f"cannot derive a repo name from {url}")

        _, other = repos.setdefault(name.casefold(), (name, normalized))
        if other != normalized:
            return Err(f"two URLs give the repo name {name}: {other} and {normalized}")

    return Ok(dict(repos.values()))


def _init_root(path: str | None, current_working_dir: str, repos: dict[str, str]) -> Result[Path, str]:
    """The given path. Without one: the surrounding workspace, else <cwd>/<repo> for a single repo."""
    if path is not None:
        if not path:
            return Err("the workspace path is empty")

        return Ok(Path(current_working_dir, Path(path).expanduser()).resolve())

    if found := find_root(Path(current_working_dir)):
        return Ok(found)

    if len(repos) > 1:
        return Err(f"no workspace at or above {current_working_dir}; several repos need a path: git wt init <url>... <path>")

    (name,) = repos

    return Ok(Path(current_working_dir, name).resolve())


def _clone(url: str, dest: Path) -> Result[None, str]:
    match ensure_repo_entry(dest):
        case Err(_):
            return Err("cannot update the git-wt config file")

    match clone_repository(CloneArgs(repository_link=url, dest=dest)):
        case Err(CloneErr(message=message)):
            return Err(message)
        case Err(WorktreeCreationErr()):
            return Err("cloned, but cannot create the default worktree")
        case Err(_):
            return Err("clone failed")

    return Ok(None)


def _init_repo(root: Path, url: str, row: RepoRow) -> Result[Status, str]:
    """Clone the repo, or add only the missing default worktree and main/ link."""
    bare = root / "repos" / row.repo
    # The folder must exist before a clone, so that the lock is held while the clone runs
    if not bare.is_symlink() and not bare.exists():
        bare.mkdir(parents=True)

    return guarded(bare, lambda: _init_bare(root, url, row, bare))


def _init_bare(root: Path, url: str, row: RepoRow, bare: Path) -> Result[Status, str]:
    created = False

    # An empty folder is a failed clone and counts as absent
    if not bare.is_symlink() and (not bare.exists() or (bare.is_dir() and not any(bare.iterdir()))):
        match _clone(url, bare):
            case Err(_) as err:
                return err

        created = True

    elif not is_bare_repo(bare):
        return Err(f"{bare} exists and is not a bare repository")

    else:
        origin = origin_url(bare)
        if origin != url:
            return Err(f"{bare} has the origin {origin}, not {url}")

    default = default_branch(bare)
    if default is None:
        return Err(f"cannot read the default branch of {bare}")

    worktree = bare / default
    row.path, row.branch = worktree, default

    # Repair before anything reads the worktree
    match repair_worktree(bare, worktree):
        case Err(locked):
            return Err(locked.message)
        case Ok(repaired):
            pass

    match list_worktrees(bare):
        case Err(_) as err:
            return err
        case Ok(worktrees):
            pass
            # The registration that the repair kept has no folder
            if repaired:
                worktrees.pop(os.path.realpath(worktree), None)

    if os.path.realpath(worktree) not in worktrees:
        if os.path.lexists(worktree):
            return Err(f"{worktree} exists and is not a worktree")

        match create_default_worktree(pg.Repository(str(bare)), bare, default):
            case Err(_):
                return Err(f"cannot create the default worktree {worktree}")

        created = True

    link = root / "main" / row.repo
    target = f"../repos/{row.repo}/{default}"
    match set_link(link, target):
        case Err(_) as err:
            return err
        case Ok(changed):
            created = created or changed

    match verify_link(link, target, default):
        case Err(_) as err:
            return err
        case Ok(head):
            row.head = head

    if repaired:
        return Ok(Status.REPAIRED)

    return Ok(Status.CREATED if created else Status.REUSED)
