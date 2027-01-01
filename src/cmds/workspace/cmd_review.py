import os
from pathlib import Path
from urllib.parse import unquote

from result import Err, Ok, Result

from ...errors.repo_busy_err import RepoBusyErr
from ...errors.workspace_err import WorkspaceErr
from ...exit_codes import ExitCode
from ...helpers.workspace import (
    create_folder,
    dash,
    fast_forward,
    is_bare_repo,
    is_real_entry,
    is_workspace_repo,
    list_worktrees,
    local_branch_exists,
    origin_has_branch,
    resolve_root,
    run_git,
    set_link,
    slugify,
    verify_link,
)
from ...helpers.worktree_repair import guarded, repair_worktree, repo_guard
from .agents_md import write_task_guide
from .args import ReviewArgs
from .cmd_task import pull_branch
from .pr_lookup import lookup_pr, parse_pr_url
from .report import RepoRow, Report, Status, run_rows

_NO_NUMBER = "00000"


def run_review(args: ReviewArgs) -> Result[Report, WorkspaceErr]:
    if len(args.target) not in (1, 2):
        return Err(WorkspaceErr(ExitCode.ERR_MISUSE, "review takes a PR link, or a repo and a branch"))

    match resolve_root(args.root, args.current_working_dir):
        case Err(message):
            return Err(WorkspaceErr.refused(message))
        case Ok(root):
            pass

    if len(args.target) == 1:
        match _from_link(root, args.target[0]):
            case Err(message):
                return Err(WorkspaceErr.refused(message))
            case Ok((repo, number, branch, slug)):
                pass

    else:
        repo, branch = args.target
        if not is_workspace_repo(root, repo):
            return Err(WorkspaceErr.refused(f"not in the workspace: {repo}"))

        number, slug = _NO_NUMBER, slugify(branch)

    if branch.startswith("-") or run_git(root, "check-ref-format", f"refs/heads/{branch}").returncode != 0:
        return Err(WorkspaceErr.refused(f"not a branch name: {branch!r}"))

    if not slug:
        return Err(WorkspaceErr.refused(f"cannot derive a folder name from {branch!r}"))

    # A long PR title must still fit in one file name
    name = f"PR-REVIEW-{number}-{slug}"[:255].rstrip("-")
    # Before the folder, so that a run that meets a busy repo changes nothing
    with repo_guard(root / "repos" / repo) as free:
        if not free:
            return Err(WorkspaceErr.refused(RepoBusyErr(root / "repos" / repo).message))

        match create_folder(root, name, None if number == _NO_NUMBER else f"PR-REVIEW-{number}-"):
            case Err(message):
                return Err(WorkspaceErr.refused(message))
            case Ok(folder):
                pass

        row = RepoRow(repo=repo, path=root / "repos" / repo / dash(branch), branch=branch)
        report = run_rows([row], lambda row: guarded(root / "repos" / repo, lambda: _review_repo(root, folder, row)))
        if report.done:
            write_task_guide(folder, branch, report.done, read_only=True)

    return Ok(report)


def _from_link(root: Path, url: str) -> Result[tuple[str, str, str, str], str]:
    """Repo, PR number, source branch and slug of a PR link."""
    link = parse_pr_url(url)
    if link is None:
        return Err(f"not a GitHub or Azure DevOps PR link: {url}")

    # Hosts ignore the case of repo names
    wanted = unquote(link.repo).casefold()
    entries = (root / "repos").iterdir()
    repo = next((entry.name for entry in entries if unquote(entry.name).casefold() == wanted and is_bare_repo(entry)), None)
    if repo is None:
        return Err(f"not in the workspace: {unquote(link.repo)}")

    match lookup_pr(link):
        case Err(_) as err:
            return err
        case Ok(pull_request):
            pass

    if pull_request.from_fork:
        return Err(f"PR {link.number} comes from a fork; forks are not supported")

    slug = slugify(pull_request.title) or slugify(pull_request.branch)

    return Ok((repo, link.number, pull_request.branch, slug))


def _review_repo(root: Path, folder: Path, row: RepoRow) -> Result[Status, str]:
    bare = root / "repos" / row.repo
    branch, worktree = row.branch, row.path
    link = folder / row.repo
    target = f"../repos/{row.repo}/{dash(branch)}"

    if is_real_entry(link):
        return Err(f"{link} is a real file or folder; it is not replaced")

    match origin_has_branch(bare, branch):
        case Err(_) as err:
            return err
        case Ok(False):
            return Err("source branch not on origin")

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

    registered = os.path.realpath(worktree)
    if registered in worktrees:
        # `feat/x` and `feat-x` share a folder name; never move another branch
        if worktrees[registered] != branch:
            return Err(f"{worktree} is on {worktrees[registered] or 'no branch'}, not {branch}")

        match fast_forward(worktree, branch):
            case Err(_) as err:
                return err

        status = Status.REUSED

    elif os.path.lexists(worktree):
        return Err(f"{worktree} exists and is not a worktree")

    elif other := next((path for path, checked_out in worktrees.items() if checked_out == branch), None):
        return Err(f"branch {branch} is checked out at {other}")

    else:
        had_local_branch = local_branch_exists(bare, branch)
        match pull_branch(bare, branch):
            case Err(_) as err:
                return err

        # `git wt pull` keeps a local branch that diverged, so the review could show old code
        if had_local_branch:
            match fast_forward(worktree, branch):
                case Err(_) as err:
                    return err

        status = Status.PULLED

    match set_link(link, target):
        case Err(_) as err:
            return err

    match verify_link(link, target, branch):
        case Err(_) as err:
            return err
        case Ok(head):
            row.head = head

    return Ok(Status.REPAIRED if repaired else status)
