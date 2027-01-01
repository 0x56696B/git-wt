"""
Half-made worktrees (specs/004-half-made-worktree): creation that leaves nothing behind, repair, and the guard against a second run.

git writes the index of a worktree last, so a registered worktree without an index has a checkout that never finished.
"""

import fcntl
import logging
import os
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pygit2 as pg
from result import Err, Ok, Result

from ..errors.repo_busy_err import RepoBusyErr
from ..errors.worktree_locked_err import WorktreeLockedErr

# A second flock on a new descriptor conflicts with the first, even in one process
_held: set[str] = set()


@contextmanager
def repo_guard(bare: Path) -> Iterator[bool]:
    """
    Hold the lock of the bare repo while a worktree is made or repaired. False when another run holds it.

    The lock is on the folder itself: it writes no file and ends with the process.
    """
    key = os.path.realpath(bare)
    if key in _held:
        yield True
        return

    descriptor = os.open(key, os.O_RDONLY)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return

        _held.add(key)
        try:
            yield True
        finally:
            _held.discard(key)

    finally:
        os.close(descriptor)


def guarded[T](bare: Path, step: Callable[[], Result[T, str]]) -> Result[T, str]:
    """Run one repo step of a workspace command under the lock of its bare repo."""
    with repo_guard(bare) as free:
        return step() if free else Err(RepoBusyErr(bare).message)


def repair_worktree(bare: Path, path: Path) -> Result[bool, WorktreeLockedErr]:
    """
    Remove the worktree at path when it is half-made, or registered with no folder. Ok(True) when it was removed.

    The branch stays. A locked worktree is never removed.
    """
    admin = _admin_dir(bare, path)
    if admin is None or path.is_symlink():
        return Ok(False)

    if os.path.lexists(path) and (not path.is_dir() or (admin / "index").exists()):
        return Ok(False)

    if (admin / "locked").exists():
        return Err(WorktreeLockedErr(path))

    logging.getLogger(__name__).warning("Removing a half-made or missing worktree; path=%s", path)
    discard_worktree(bare, path)

    return Ok(True)


def create_worktree(repo: pg.Repository, name: str, path: Path, ref: pg.Reference | None = None, keep_entry: bool = False) -> None:
    """
    `add_worktree` that leaves no folder and no registration when the checkout fails.

    Without ref it also makes the branch name; removing that branch is the job of the caller. keep_entry is for a
    repair: the registration stays, so that the next run repairs it again and reuses its branch.
    """
    admin = Path(repo.path, "worktrees", name)
    # Whatever was there before the call is not ours to remove
    made = [entry for entry in ((path,) if keep_entry else (path, admin)) if not os.path.lexists(entry)]

    try:
        repo.add_worktree(name, str(path), *([] if ref is None else [ref]))
    except (OSError, pg.GitError):
        for entry in made:
            shutil.rmtree(entry, ignore_errors=True)

        raise


def discard_worktree(bare: Path, path: Path, keep_entry: bool = False) -> None:
    """Remove the folder and the registration of the worktree at path. keep_entry: see `create_worktree`."""
    admin = _admin_dir(bare, path)
    if admin is not None:
        # First, so that a run stopped in the middle of the removal leaves a half-made worktree
        (admin / "index").unlink(missing_ok=True)

    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)

    if admin is not None and not keep_entry:
        shutil.rmtree(admin)


def delete_branch(repo: pg.Repository, branch: str) -> None:
    if repo.branches.local.get(branch) is not None:
        repo.branches.local.delete(branch)


def _admin_dir(bare: Path, path: Path) -> Path | None:
    """The folder <bare>/worktrees/<name> that registers path."""
    wanted = os.path.realpath(path)
    for admin in Path(bare, "worktrees").glob("*"):
        try:
            pointer = (admin / "gitdir").read_text().strip()
        except OSError:
            continue

        # `<worktree>/.git`, absolute or relative to admin
        if os.path.realpath(os.path.dirname(os.path.join(admin, pointer))) == wanted:
            return admin

    return None
