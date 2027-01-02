import logging
from pathlib import Path

import pygit2 as pg
from result import Err, Ok, Result

from ...errors.fetch_err import FetchErr
from ...errors.not_bare_repo_err import NotBareRepoErr
from ...errors.remote_branch_not_found_err import RemoteBranchNotFoundErr
from ...errors.repo_busy_err import RepoBusyErr
from ...errors.worktree_already_exists import WorktreeAlreadyExistsErr
from ...errors.worktree_creation_err import WorktreeCreationErr
from ...helpers.auth_agent_callback import AuthAgentCallback
from ...helpers.find_git import get_git_dir
from ...helpers.worktree_repair import create_worktree, delete_branch, repair_worktree, repo_guard
from .args_pull import PullArgs
from .result_pull import PullWorktreeErr


def pull_worktree(pull_args: PullArgs) -> Result[bool, PullWorktreeErr]:
    """Fetch a branch and create its worktree. Ok(True) when a half-made or missing one was replaced."""
    log = logging.getLogger(__name__)

    sanitized_branch_name: str = pull_args.branch_name.replace("/", "-")
    current_path: str = pull_args.current_working_dir

    log.debug(
        "Attempting to pull worktree; branch_name=%s, sanitized_branch_name=%s, current_path=%s",
        pull_args.branch_name,
        sanitized_branch_name,
        current_path,
    )

    git_dir = get_git_dir(current_path)
    if not git_dir:
        log.warning("This isn't a bare git repository; branch_name=%s, current_path=%s", pull_args.branch_name, current_path)
        return Err(NotBareRepoErr())

    with repo_guard(Path(git_dir)) as free:
        if not free:
            return Err(RepoBusyErr(Path(git_dir)))

        return _pull_worktree(pull_args, git_dir, sanitized_branch_name)


def _pull_worktree(pull_args: PullArgs, git_dir: str, sanitized_branch_name: str) -> Result[bool, PullWorktreeErr]:
    log = logging.getLogger(__name__)

    log.info("Git repository found; git_dir=%s", git_dir)
    bare_repo: pg.Repository = pg.Repository(git_dir, flags=pg.enums.RepositoryOpenFlag.BARE)

    log.debug("Repository opened; repository=%s", bare_repo)

    if not bare_repo.is_bare:
        log.warning("This isn't a bare git repository; branch_name=%s, git_dir=%s", pull_args.branch_name, git_dir)
        return Err(NotBareRepoErr())

    wt_path: Path = Path(git_dir, sanitized_branch_name).absolute()
    match repair_worktree(Path(git_dir), wt_path):
        case Err(_) as err:
            return err
        case Ok(repaired):
            pass

    had_branch = bare_repo.branches.local.get(pull_args.branch_name) is not None

    try:
        log.debug("Fetching branch from origin; branch_name=%s", pull_args.branch_name)
        remote: pg.Remote = bare_repo.remotes["origin"]
        _ = remote.fetch(refspecs=[f"refs/heads/{pull_args.branch_name}:refs/heads/{pull_args.branch_name}"], callbacks=AuthAgentCallback())
        log.info("Fetched branch from origin; branch_name=%s", pull_args.branch_name)
    except (KeyError, pg.GitError) as e:
        log.error("Failed to fetch from origin; branch_name=%s, error=%s", pull_args.branch_name, e)
        return Err(FetchErr())

    try:
        branch_ref: pg.Reference = bare_repo.lookup_reference(f"refs/heads/{pull_args.branch_name}")
        log.debug("Branch ref resolved; branch_name=%s, target=%s", pull_args.branch_name, branch_ref.target)
    except (KeyError, pg.GitError) as e:
        log.error("Branch not found after fetch; branch_name=%s, error=%s", pull_args.branch_name, e)
        return Err(RemoteBranchNotFoundErr())

    log.debug("Preparing to create worktree; worktree_path=%s, worktree_name=%s, repository=%s", wt_path, sanitized_branch_name, bare_repo)

    try:
        create_worktree(bare_repo, sanitized_branch_name, wt_path, branch_ref)
        log.info("Successfully created a worktree; worktree_name=%s, branch_name=%s", sanitized_branch_name, pull_args.branch_name)
    except pg.AlreadyExistsError:
        log.error(
            "Worktree with the same name already exists; worktree_path=%s, worktree_name=%s, repository=%s",
            wt_path,
            sanitized_branch_name,
            bare_repo,
        )
        return Err(WorktreeAlreadyExistsErr())
    except (OSError, pg.GitError) as e:
        log.error(
            "Worktree creation failed; worktree_path=%s, worktree_name=%s, repository=%s, error=%s",
            wt_path,
            sanitized_branch_name,
            bare_repo,
            e,
        )
        if not had_branch:
            delete_branch(bare_repo, pull_args.branch_name)

        return Err(WorktreeCreationErr())

    return Ok(repaired)
