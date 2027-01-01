import os
import re
from contextlib import chdir
from pathlib import Path

import pygit2 as pg
from result import Err, Ok, Result

from ...errors.copy_err import CopyErr
from ...errors.fetch_err import FetchErr
from ...errors.local_branch_exists_err import LocalBranchExistsErr
from ...errors.remote_branch_not_found_err import RemoteBranchNotFoundErr
from ...errors.repo_busy_err import RepoBusyErr
from ...errors.workspace_err import WorkspaceErr
from ...errors.worktree_already_exists import WorktreeAlreadyExistsErr
from ...helpers.config_file import get_repo_exclude
from ...helpers.workspace import (
    create_folder,
    current_branch,
    dash,
    default_branch,
    fast_forward,
    is_real_entry,
    is_workspace_repo,
    list_repos,
    list_worktrees,
    local_branch_exists,
    origin_has_branch,
    resolve_root,
    set_link,
    validate_slug,
    verify_link,
)
from ...helpers.worktree_repair import create_worktree, delete_branch, discard_worktree, guarded, repair_worktree, repo_guards
from ..add.args_add import AddArgs
from ..add.cmd_add import add_worktree, copy_ignored_files
from ..pull.args_pull import PullArgs
from ..pull.cmd_pull import pull_worktree
from .agents_md import write_task_guide
from .args import TaskArgs
from .report import RepoRow, Report, Status, run_rows

_BRANCH_PREFIXES = {"BUG": "fix", "STORY": "feat", "ISSUE": "feat", "POC": "poc", "RESEARCH": "research", "CHORE": "chore"}
_NO_TICKET = "00000"


def run_task(args: TaskArgs) -> Result[Report, WorkspaceErr]:
    # Every input is checked before the first change
    task_type = args.task_type.upper()
    if task_type not in _BRANCH_PREFIXES:
        return Err(WorkspaceErr.refused(f"unknown type {args.task_type}; use one of {', '.join(_BRANCH_PREFIXES)}"))

    if not re.fullmatch(r"[0-9]+", args.number):
        return Err(WorkspaceErr.refused(f"the number must be digits, or {_NO_TICKET} without a ticket: {args.number}"))

    if not validate_slug(args.slug):
        return Err(WorkspaceErr.refused(f"the slug must be lower-case words joined by '-': {args.slug!r}"))

    match resolve_root(args.root, args.current_working_dir):
        case Err(message):
            return Err(WorkspaceErr.refused(message))
        case Ok(root):
            pass

    match _select_repos(root, args.repos):
        case Err(message):
            return Err(WorkspaceErr.refused(message))
        case Ok(repos):
            pass

    unique_prefix = None if args.number == _NO_TICKET else f"{task_type}-{args.number}-"
    # Before the folder, so that a run that meets a busy repo changes nothing
    with repo_guards(root / "repos" / repo for repo in repos) as busy:
        if busy is not None:
            return Err(WorkspaceErr.refused(RepoBusyErr(busy).message))

        match create_folder(root, f"{task_type}-{args.number}-{args.slug}", unique_prefix):
            case Err(message):
                return Err(WorkspaceErr.refused(message))
            case Ok(folder):
                pass

        ticket = "" if args.number == _NO_TICKET else f"{args.number}-"
        branch = f"{_BRANCH_PREFIXES[task_type]}-{ticket}{args.slug}"

        rows = [RepoRow(repo=repo, path=root / "repos" / repo / branch, branch=branch) for repo in repos]
        report = run_rows(rows, lambda row: guarded(root / "repos" / row.repo, lambda: _task_repo(root, folder, row)))
        if report.done:
            write_task_guide(folder, branch, report.done)

    return Ok(report)


def _select_repos(root: Path, names: tuple[str, ...]) -> Result[list[str], str]:
    if not names:
        return list_repos(root)

    unknown = [name for name in names if not is_workspace_repo(root, name)]
    if unknown:
        return Err(f"not in the workspace: {', '.join(unknown)}")

    return Ok(list(dict.fromkeys(names)))


def pull_branch(bare: Path, branch: str) -> Result[None, str]:
    """`git wt pull` run on bare."""
    match pull_worktree(PullArgs(branch_name=branch, current_working_dir=str(bare))):
        case Err(FetchErr()):
            return Err(f"cannot fetch {branch} from origin")
        case Err(RemoteBranchNotFoundErr()):
            return Err("source branch not on origin")
        case Err(WorktreeAlreadyExistsErr()):
            return Err(f"a worktree named {dash(branch)} is already registered")
        case Err(_):
            return Err(f"cannot create a worktree for {branch}")

    return Ok(None)


def _add_new_branch(bare: Path, default: str, branch: str) -> Result[None, str]:
    """`git wt add` of a new branch, started from the newest default branch."""
    if local_branch_exists(bare, branch):
        return Err(f"local branch {branch} exists without a worktree")

    default_worktree = bare / default
    if not default_worktree.is_dir():
        return Err(f"default worktree {default_worktree} is missing; run git wt init to add it")

    # The pull below would merge into whatever is checked out there
    checked_out = current_branch(default_worktree)
    if checked_out != default:
        return Err(f"{default_worktree} is on {checked_out or 'no branch'}, not {default}")

    match fast_forward(default_worktree, default):
        case Err(reason):
            return Err(f"cannot move {default} forward: {reason}")

    # add_worktree finds the bare repo from the current folder only
    with chdir(bare):
        result = add_worktree(AddArgs(branch, default, False, [], False))

    match result:
        case Err(CopyErr(message=message)):
            return Err(f"copying ignored files failed: {message}")
        case Err(LocalBranchExistsErr()):
            return Err(f"local branch {branch} exists without a worktree")
        case Err(WorktreeAlreadyExistsErr()):
            return Err(f"a worktree named {branch} is already registered")
        case Err(_):
            return Err(f"cannot create a worktree for {branch}")

    return Ok(None)


def _copy_from_default(bare: Path, default: str, worktree: Path) -> Result[None, str]:
    """Copy the ignored files that `git wt add` would have copied and worktree does not have."""
    default_worktree = bare / default
    if not default_worktree.is_dir():
        return Err(f"default worktree {default_worktree} is missing; run git wt init to add it")

    match get_repo_exclude(str(bare)):
        case Err(_):
            return Err("cannot read the git-wt config file")
        case Ok(exclude):
            pass

    match copy_ignored_files(default_worktree, worktree, exclude):
        case Err(CopyErr(message=message)):
            return Err(f"copying ignored files failed: {message}")

    return Ok(None)


def _task_repo(root: Path, folder: Path, row: RepoRow) -> Result[Status, str]:
    bare = root / "repos" / row.repo
    branch, worktree = row.branch, row.path
    link = folder / row.repo
    target = f"../repos/{row.repo}/{branch}"

    if is_real_entry(link):
        return Err(f"{link} is a real file or folder; it is not replaced")

    default = default_branch(bare)
    if default is None:
        return Err(f"cannot read the default branch of {bare}")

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

    needs_copy = False
    had_branch = local_branch_exists(bare, branch)
    registered = os.path.realpath(worktree)
    if registered in worktrees:
        if worktrees[registered] != branch:
            return Err(f"{worktree} is on {worktrees[registered] or 'no branch'}, not {branch}")

        status = Status.REUSED
        # The link is made last: without it, an earlier run may have stopped while it copied
        needs_copy = not (link.is_symlink() and os.readlink(link) == target)

    elif os.path.lexists(worktree):
        return Err(f"{worktree} exists and is not a worktree")

    elif other := next((path for path, checked_out in worktrees.items() if checked_out == branch), None):
        return Err(f"branch {branch} is checked out at {other}")

    # The repaired worktree keeps the branch of the broken one
    elif repaired and had_branch:
        repo = pg.Repository(str(bare))
        create_worktree(repo, branch, worktree, repo.lookup_reference(f"refs/heads/{branch}"))
        status = Status.CREATED
        needs_copy = True

    else:
        match origin_has_branch(bare, branch):
            case Err(_) as err:
                return err

            case Ok(True):
                match pull_branch(bare, branch):
                    case Err(_) as err:
                        return err

                status = Status.PULLED
                needs_copy = True

            case Ok(False):
                match _add_new_branch(bare, default, branch):
                    case Err(_) as err:
                        return err

                status = Status.CREATED

    if needs_copy:
        match _copy_from_default(bare, default, worktree):
            case Err(_) as err:
                # Only a worktree of this run is removed
                if status is not Status.REUSED:
                    discard_worktree(bare, worktree, keep_entry=repaired)
                    if not had_branch:
                        delete_branch(pg.Repository(str(bare)), branch)

                return err

    match set_link(link, target):
        case Err(_) as err:
            return err

    match verify_link(link, target, branch):
        case Err(_) as err:
            return err
        case Ok(head):
            row.head = head

    return Ok(Status.REPAIRED if repaired else status)
