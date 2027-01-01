import logging
import os
from collections.abc import Callable
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from shutil import copy2, copytree
from tempfile import mkstemp

import pygit2 as pg
from result import Err, Ok, Result

from ...errors.copy_err import CopyErr
from ...errors.derived_branch_does_not_exist import DeriveBranchDoesNotExist
from ...errors.local_branch_exists_err import LocalBranchExistsErr
from ...errors.no_fast_forward_merge import NoFastForwardMerge
from ...errors.not_bare_repo_err import NotBareRepoErr
from ...errors.repo_busy_err import RepoBusyErr
from ...errors.worktree_already_exists import WorktreeAlreadyExistsErr
from ...errors.worktree_creation_err import WorktreeCreationErr
from ...helpers.config_file import get_repo_exclude
from ...helpers.find_git import get_git_dir
from ...helpers.worktree_repair import create_worktree, delete_branch, discard_worktree, repair_worktree, repo_guard
from .args_add import AddArgs
from .result_add import AddWorktreeError


def add_worktree(add_args: AddArgs) -> Result[bool, AddWorktreeError]:
    """Create the worktree of a new branch. Ok(True) when a half-made or missing one was replaced."""
    log = logging.getLogger(__name__)

    branch_name: str = add_args.new_branch_name if add_args.should_nest_dirs else add_args.new_branch_name.replace("/", "-")
    current_path: str = os.getcwd()

    log.debug(
        "Attempting to find git dir; should_nest_dirs=%s, branch_path=%s, current_path=%s",
        add_args.should_nest_dirs,
        branch_name,
        current_path,
    )

    git_dir = get_git_dir(current_path)
    if not git_dir:
        log.warning(
            "This isn't a bare git repository; should_nest_dirs=%s, branch_path=%s, current_path=%s",
            add_args.should_nest_dirs,
            branch_name,
            current_path,
        )
        return Err(NotBareRepoErr())

    with repo_guard(Path(git_dir)) as free:
        if not free:
            return Err(RepoBusyErr(Path(git_dir)))

        return _add_worktree(add_args, git_dir, branch_name)


def _add_worktree(add_args: AddArgs, git_dir: str, branch_name: str) -> Result[bool, AddWorktreeError]:
    log = logging.getLogger(__name__)

    derived_branch_exists: Path = Path(git_dir, add_args.derive_from_branch)
    if not derived_branch_exists.exists(follow_symlinks=True):
        log.warning(
            "Derived branch does not exist; derived_branch_path=%s",
            str(derived_branch_exists.absolute),
        )
        return Err(DeriveBranchDoesNotExist())

    # TODO: Specify the repo to be based on the derived_branch
    log.info("Git repository found; git_dir=%s", git_dir)
    bare_repo: pg.Repository = pg.Repository(git_dir, flags=pg.enums.RepositoryOpenFlag.BARE)

    log.debug("Repository opened; repository=%s", bare_repo)

    # Technically shouldn't be hittable, as get_git_dir checks for that
    if not bare_repo.is_bare:
        log.warning(
            "This isn't a bare git repository; should_nest_dirs=%s, branch_path=%s, git_dir=%s",
            add_args.should_nest_dirs,
            branch_name,
            git_dir,
        )
        return Err(NotBareRepoErr())

    # Read before the worktree exists, so a broken config changes nothing
    exclude = add_args.exclude
    if not exclude:
        match get_repo_exclude(git_dir):
            case Err(_) as err:
                return err
            case Ok(configured):
                exclude = configured

    wt_path = Path(git_dir, branch_name).absolute()
    match repair_worktree(Path(git_dir), wt_path):
        case Err(_) as err:
            return err
        case Ok(repaired):
            pass

    # A new branch with the same name would fail later; only a repair reuses a branch without a worktree
    existing_branch = bare_repo.branches.local.get(branch_name)
    if existing_branch is not None and not repaired and not existing_branch.is_checked_out():
        log.warning("Branch exists without a worktree; branch=%s", branch_name)
        return Err(LocalBranchExistsErr(branch_name))

    # TODO: Check if this fetches main branch, if configured
    # remote = repo.remotes["origin"]
    # transfer_progress = remote.fetch(prune=FetchPrune.NO_PRUNE, proxy=True)
    #
    # log.info("Fetched commits from origin; num_fetched_commits=%s", transfer_progress.total_deltas)

    remote_branch = bare_repo.lookup_reference(f"refs/heads/{add_args.derive_from_branch}").peel(pg.Commit)
    analysis, _ = bare_repo.merge_analysis(remote_branch.id)

    log.debug(
        "Derived branch info; derive_branch_ref=%s, analysis=%s",
        remote_branch.id,
        analysis,
    )

    if analysis & pg.GIT_MERGE_ANALYSIS_UP_TO_DATE:
        log.info(
            "Derived branch already up to date; derive_from_branch=%s",
            add_args.derive_from_branch,
        )

    elif analysis & pg.GIT_MERGE_ANALYSIS_FASTFORWARD:
        bare_repo.lookup_reference(f"refs/heads/{add_args.derive_from_branch}").set_target(remote_branch.id)

        # TODO: this whole block needs rewriting when fetch lands.
        # remote_branch must be peeled from refs/remotes/origin/{branch} (remote-tracking ref),
        # not refs/heads/{branch} (local ref), which is always already at target — making
        # set_target() a structural no-op regardless of whether fetch runs.
        # log.info("Fast-forwarded ref branch; fast_forwarded=%s", remote_branch.id)

    else:
        # True merge required — pygit2 can do it but you'd need to handle conflicts
        return Err(NoFastForwardMerge())

    log.debug(
        "Preparing to create worktree; worktree_path=%s, worktree_name=%s, repository=%s",
        wt_path,
        branch_name,
        bare_repo,
    )

    try:
        create_worktree(bare_repo, branch_name, wt_path, existing_branch if repaired else None, keep_entry=repaired)

    except pg.AlreadyExistsError:
        log.error(
            "Worktree with the same name already exists; worktree_path=%s, worktree_name=%s, repository=%s",
            wt_path,
            branch_name,
            bare_repo,
        )

        return Err(WorktreeAlreadyExistsErr())

    except (OSError, pg.GitError) as e:
        log.error(
            "Worktree opening failed; worktree_path=%s, worktree_name=%s, repository=%s, error=%s",
            wt_path,
            branch_name,
            bare_repo,
            e,
        )
        if existing_branch is None:
            delete_branch(bare_repo, branch_name)

        return Err(WorktreeCreationErr())

    log.info("Successfully created a worktree; worktree_name=%s, branch_name=%s", branch_name, branch_name)

    match copy_ignored_files(Path(git_dir, add_args.derive_from_branch), wt_path, exclude):
        case Err(_) as err:
            discard_worktree(Path(git_dir), wt_path, keep_entry=repaired)
            if existing_branch is None:
                delete_branch(bare_repo, branch_name)

            return err

    return Ok(repaired)


def copy_ignored_files(source: Path, target: Path, exclude: list[str]) -> Result[None, CopyErr]:
    """
    Copy the git-ignored entries of the source worktree to the same relative paths in target.

    An existing file in target is never overwritten, so a second call only adds what is missing.
    """
    log = logging.getLogger(__name__)

    log.info("Preparing for file copying; copy_from=%s, copy_to=%s", source, target)

    patterns = [pattern.rstrip("/") for pattern in exclude]
    # "all" lists the ignored files inside untracked folders; "no" and "normal" leave them out.
    status = pg.Repository(source).status(untracked_files="all", ignored=True)

    try:
        for entry, flags in status.items():
            # The status also holds modified tracked files
            if not flags & pg.enums.FileStatus.IGNORED:
                continue

            relative = PurePosixPath(entry)
            # The folders count too, so that a folder pattern also excludes the files listed inside it
            paths = (relative, *relative.parents[:-1])
            if any(fnmatch(path.name, pattern) or fnmatch(str(path), pattern) for path in paths for pattern in patterns):
                log.debug("Excluded from copy; entry=%s", entry)
                continue

            src = source / relative
            dst = target / relative
            if dst.is_symlink() or dst.is_file():
                continue

            if src.is_dir():
                ignore = _skip_existing(src, dst) if dst.exists() else None
                copytree(src, dst, symlinks=True, dirs_exist_ok=True, ignore=ignore, copy_function=_copy_whole)

            elif src.is_file() and src.name != ".git":
                dst.parent.mkdir(parents=True, exist_ok=True)
                _copy_whole(src, dst)

            else:
                log.debug("Neither a dir, nor a file, that should be copied; file=%s", src)
                continue

            log.info("Copied ignored file; file=%s", dst)

    except OSError as os_err:
        log.error("A copy error occurred; err=%s", os_err)
        return Err(CopyErr(str(os_err)))

    return Ok(None)


def _copy_whole(source: str | Path, target: str | Path) -> None:
    """
    copy2 that never leaves a partial file at target, which a later run would take as copied.
    """
    handle, partial = mkstemp(prefix=".git-wt-", dir=os.path.dirname(target))
    os.close(handle)
    try:
        copy2(source, partial)
        os.replace(partial, target)
    finally:
        Path(partial).unlink(missing_ok=True)


def _skip_existing(source: Path, target: Path) -> Callable[[str, list[str]], list[str]]:
    """Build a copytree `ignore` callback that leaves the files of target untouched."""

    def ignore(directory: str, names: list[str]) -> list[str]:
        destination = target / Path(directory).relative_to(source)
        return [name for name in names if (destination / name).is_symlink() or (destination / name).is_file()]

    return ignore
