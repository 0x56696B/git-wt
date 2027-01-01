import logging
import os
from pathlib import Path

import click
from result import Err, Ok, Result

from .cmds.add.args_add import AddArgs
from .cmds.add.cmd_add import add_worktree
from .cmds.clone.args_clone import CloneArgs
from .cmds.clone.cmd_clone import clone_repository
from .cmds.config.args_config import ConfigArgs
from .cmds.config.cmd_config import configure
from .cmds.destroy.args_destroy import DestroyArgs
from .cmds.destroy.cmd_destroy import destroy_repo
from .cmds.list.args_list import ListArgs
from .cmds.list.cmd_list import list_worktrees
from .cmds.pull.args_pull import PullArgs
from .cmds.pull.cmd_pull import pull_worktree
from .cmds.rm.args_rm import RmArgs
from .cmds.rm.cmd_rm import remove_worktree
from .cmds.workspace.args import InitArgs, ReviewArgs, TaskArgs
from .cmds.workspace.cmd_init import run_init
from .cmds.workspace.cmd_review import run_review
from .cmds.workspace.cmd_task import run_task
from .cmds.workspace.report import Report
from .errors.clone_err import CloneErr
from .errors.config_perm_err import ConfigPermErr
from .errors.config_read_err import ConfigReadErr
from .errors.config_write_err import ConfigWriteErr
from .errors.copy_err import CopyErr
from .errors.derived_branch_does_not_exist import DeriveBranchDoesNotExist
from .errors.destroy_err import DestroyErr
from .errors.directory_not_empty import DirectoryNotEmpty
from .errors.directory_not_found_err import DirectoryNotFoundErr
from .errors.fetch_err import FetchErr
from .errors.local_branch_exists_err import LocalBranchExistsErr
from .errors.no_fast_forward_merge import NoFastForwardMerge
from .errors.not_bare_repo_err import NotBareRepoErr
from .errors.path_cannot_be_file import PathCannotBeFile
from .errors.remote_branch_not_found_err import RemoteBranchNotFoundErr
from .errors.unmerged_changes_err import UnmergedChangesErr
from .errors.workspace_err import WorkspaceErr
from .errors.worktree_already_exists import WorktreeAlreadyExistsErr
from .errors.worktree_creation_err import WorktreeCreationErr
from .errors.worktree_not_found_err import WorktreeNotFoundErr
from .errors.worktree_remove_err import WorktreeRemoveErr
from .exit_codes import ExitCode
from .helpers.config_file import ensure_repo_entry
from .helpers.logger import setup_logging


@click.group()
@click.version_option("1.1.0")
def cli():
    """A git-worktree extension to make using worktrees a pain of the past"""
    setup_logging()


@cli.command()
@click.argument("NEW_BRANCH_NAME", type=str)
@click.argument("DERIVE_FROM_BRANCH", type=str, required=False)
@click.option(
    "--force",
    "-f",
    is_flag=True,
    default=False,
    help="Force checkout, even if branch already exists locally",
)
@click.option(
    "--exclude",
    "-e",
    type=str,
    multiple=True,
    help="""
Exclude files from being copied over. Provide a comma-seperated list, or repeat the option

Example: `--exclude="node_modules,dist,target,bin"`

WARNING: This can override the config file
""",
)
def add(
    new_branch_name: str,
    derive_from_branch: str,
    exclude: tuple[str, ...] = (),
    force: bool = False,
):
    """
    Create a worktree

    NOTE: This copies over ONLY files configured for the current repository in the git-wt config

    NOTE: Slashes(`/`) in the branch name will be replaced with dash(`-`) to avoid directory nesting
    """

    # Take these from config
    should_nest_dirs: bool = False
    exclude_files_from_copy: list[str] = [pattern.strip() for value in exclude for pattern in value.split(",") if pattern.strip()]

    add_args = AddArgs(
        new_branch_name,
        derive_from_branch,
        should_nest_dirs,
        exclude_files_from_copy,
        force,
    )

    worktree_creaton_res = add_worktree(add_args)

    log = logging.getLogger(__name__)
    log.debug("Repository creation result; result=%s", worktree_creaton_res)

    match worktree_creaton_res:
        case Err(NotBareRepoErr()):
            log.error("Cannot find a BARE git repository in the current working directory.")
            exit(ExitCode.ERR_NOT_BARE_REPO)

        case Err(WorktreeCreationErr()):
            log.error("An error occurred while trying to create the new branch. Please, try again.")
            exit(ExitCode.ERR_WORKTREE)

        case Err(DeriveBranchDoesNotExist()):
            log.error("The derived branch does not exist. A worktree from it cannot be created.")
            exit(ExitCode.ERR_BRANCH_MISSING)

        case Err(NoFastForwardMerge()):
            log.error("The derived branch has conflicts and cannot fast-forward changes from origin.")
            exit(ExitCode.ERR_NO_FF_MERGE)

        case Err(LocalBranchExistsErr(branch_name=name)):
            log.error("Branch %s exists locally without a worktree. git wt add cannot reuse it.", name)
            exit(ExitCode.ERR_WORKTREE)

        case Err(ConfigReadErr()):
            log.error("Failed to read the config file.")
            exit(ExitCode.ERR_CONFIG_READ)

        case Err(CopyErr(message=message)):
            log.error("Worktree created, but copying ignored files failed: %s", message)
            exit(ExitCode.ERR_WORKSPACE)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(None):
            log.info("Successfully created new worktree")
            exit(ExitCode.SUCCESS)


@cli.command()
@click.option(
    "--add-command",
    type=str,
    multiple=True,
    metavar="<CMD>",
    help="Command to run after successful worktree creation. Can be repeated for multiple commands. Automatically ran after `git wt add`.",
)
@click.option(
    "--remove-command",
    type=str,
    multiple=True,
    metavar="<CMD>",
    help="Command to run after successful worktree removal. Can be repeated for multiple commands. Automatically ran after `git wt rm`.",
)
@click.option(
    "--exclude",
    "-e",
    type=str,
    multiple=True,
    metavar="<GLOB>",
    help="Glob pattern of files to exclude when copying after worktree creation. Can be repeated to specify multiple patterns.",
)
@click.option(
    "--default-branch",
    type=str,
    default="",
    metavar="<BRANCH>",
    help="Default branch name to derive new worktrees from.",
)
@click.option(
    "--list",
    "-l",
    is_flag=True,
    default=False,
    help="""
        List configured entries.

        NOTE: This command will store different configuration for each repository.

        Example: ["node_modules", "cache"]

        The `git wt add` wouldn't need `--exclude "node_modules" --exclude "cache"` every time it's ran in the configured repo.
    """,
)
def config(
    add_command: tuple[str, ...],
    remove_command: tuple[str, ...],
    exclude: tuple[str, ...],
    default_branch: str,
    list: bool,
):
    log = logging.getLogger(__name__)

    config_args = ConfigArgs(
        current_working_dir=os.getcwd(),
        add_commands=add_command,
        remove_commands=remove_command,
        copy_exclude=exclude,
        default_branch_name=default_branch,
        list=list,
    )

    config_res = configure(config_args)

    log.debug("Config result; result=%s", config_res)

    match config_res:
        case Err(NotBareRepoErr()):
            log.error("Cannot find a BARE git repository in the current working directory.")
            exit(ExitCode.ERR_NOT_BARE_REPO)

        case Err(ConfigReadErr()):
            log.error("Failed to read the config file.")
            exit(ExitCode.ERR_CONFIG_READ)

        case Err(ConfigWriteErr()):
            log.error("Failed to write to the config file.")
            exit(ExitCode.ERR_CONFIG_WRITE)

        case Err(ConfigPermErr()):
            log.error("Insufficient permissions to access the config file.")
            exit(ExitCode.ERR_CONFIG_PERM)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(None):
            log.info("Config updated successfully")
            exit(ExitCode.SUCCESS)


@cli.command()
@click.argument("REPOSITORY", required=True, type=str)
@click.argument("DIRECTORY", required=True, type=str)
def clone(repository: str, directory: str):
    """
    Clone a repository as a bare-repo.\n
    Works as replacement for `git clone <repo> <directory>`.\n
    Will create the directory, if it doesn't exist.
    """

    log = logging.getLogger(__name__)

    dest = Path(directory)
    log.debug("Created destination; dest=%s", dest.absolute())

    entry_res = ensure_repo_entry(dest)
    match entry_res:
        case Err(ConfigReadErr()):
            log.error("Failed to read the config file.")

            exit(ExitCode.ERR_CONFIG_READ)

        case Err(ConfigWriteErr()):
            log.error("Failed to write to the config file.")

            exit(ExitCode.ERR_CONFIG_WRITE)

        case Err(ConfigPermErr()):
            log.error("Insufficient permissions to access the config file.")

            exit(ExitCode.ERR_CONFIG_PERM)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(_):
            pass

    clone_args = CloneArgs(repository_link=repository, dest=dest)

    clone_res = clone_repository(clone_args)

    log.debug("Repository cloning result; result=%s", clone_res)

    match clone_res:
        case Err(PathCannotBeFile()):
            log.error("The provided path cannot be a file.")
            exit(ExitCode.ERR_PATH_IS_FILE)

        case Err(DirectoryNotEmpty()):
            log.error("Directory is not empty. Cloning in it may overwrite files")
            exit(ExitCode.ERR_DIR_NOT_EMPTY)

        case Err(WorktreeCreationErr()):
            log.error("Repository cloned but failed to create the default worktree.")
            exit(ExitCode.ERR_WORKTREE)

        case Err(CloneErr(message=message)):
            log.error("Clone failed: %s", message)
            exit(ExitCode.ERR_CLONE)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(repo):
            log.info(
                "Repository cloned successfully; repo_workdir=%s, repo_path=%s",
                repo.workdir,
                repo.path,
            )
            exit(ExitCode.SUCCESS)


@cli.command()
@click.argument("BRANCH_NAMES", nargs=-1, required=True, type=str)
@click.option(
    "--force",
    "-f",
    is_flag=True,
    default=False,
    help="Remove even if the branch has commits not present in the default branch.",
)
def rm(branch_names: tuple[str, ...], force: bool):
    """Remove one or more worktrees."""

    log = logging.getLogger(__name__)

    rm_args = RmArgs(branch_names=branch_names, current_working_dir=os.getcwd(), force=force)

    rm_res = remove_worktree(rm_args)

    log.debug("Worktree removal result; result=%s", rm_res)

    match rm_res:
        case Err(NotBareRepoErr()):
            log.error("Cannot find a BARE git repository in the current working directory.")
            exit(ExitCode.ERR_NOT_BARE_REPO)

        case Err(WorktreeNotFoundErr()):
            log.error("Worktree not found.")
            exit(ExitCode.ERR_WORKTREE_MISSING)

        case Err(UnmergedChangesErr()):
            log.error("Branch has commits not in the default branch. Use --force to override.")
            exit(ExitCode.ERR_UNMERGED)

        case Err(WorktreeRemoveErr()):
            log.error("Failed to remove worktree.")
            exit(ExitCode.ERR_WORKTREE)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(None):
            log.info("Worktrees successfully cleaned up; branch_names=%s", branch_names)
            exit(ExitCode.SUCCESS)


@cli.command()
@click.argument("DIRECTORY", required=True, type=str)
@click.option("--force", "-f", is_flag=True, default=False, help="Skip confirmation prompt.")
def destroy(directory: str, force: bool):
    """
    Destroy an entire bare-repo worktree directory.

    Removes the DIRECTORY and all its contents (bare repo + all worktrees),
    then removes the corresponding entry from the git-wt config file
    (~/.config/git-wt/config.toml).

    \b
    WARNING: This is irreversible. All worktrees, branches, and uncommitted
    changes inside DIRECTORY will be permanently deleted.

    \b
    Example:
        git wt destroy ~/projects/my-project

    \b
    This is the inverse of `git wt clone`. Use `git wt rm` to remove
    individual worktrees instead.
    """

    log = logging.getLogger(__name__)

    if not force:
        _ = click.confirm(
            f"This will permanently delete '{directory}' and all its contents. Continue?",
            abort=True,
        )

    destroy_args = DestroyArgs(directory=directory, force=force)

    destroy_res = destroy_repo(destroy_args)

    log.debug("Destroy result; result=%s", destroy_res)

    match destroy_res:
        case Err(DirectoryNotFoundErr()):
            log.error("Directory does not exist; directory=%s", directory)
            exit(ExitCode.ERR_DIR_NOT_FOUND)

        case Err(NotBareRepoErr()):
            log.error("Directory is not a bare git repository; directory=%s", directory)
            exit(ExitCode.ERR_NOT_BARE_REPO)

        case Err(DestroyErr()):
            log.error("Failed to remove directory; directory=%s", directory)
            exit(ExitCode.ERR_GENERAL)

        case Err(ConfigReadErr()):
            log.error("Failed to read the config file.")
            exit(ExitCode.ERR_CONFIG_READ)

        case Err(ConfigWriteErr()):
            log.error("Failed to write to the config file.")
            exit(ExitCode.ERR_CONFIG_WRITE)

        case Err(ConfigPermErr()):
            log.error("Insufficient permissions to access the config file.")
            exit(ExitCode.ERR_CONFIG_PERM)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(None):
            log.info("Bare repository destroyed successfully; directory=%s", directory)
            exit(ExitCode.SUCCESS)


@cli.command()
@click.argument("BRANCH_NAME", type=str)
def pull(branch_name: str):
    """
    Pull a branch from origin and create a worktree for it.

    Fetches BRANCH_NAME from origin, then creates a new worktree at
    <bare_repo>/<sanitized_branch_name>. Slashes(`/`) in the branch name
    will be replaced with dash(`-`) to avoid directory nesting.
    """

    log = logging.getLogger(__name__)

    pull_args: PullArgs = PullArgs(branch_name=branch_name, current_working_dir=os.getcwd())

    pull_res = pull_worktree(pull_args)

    log.debug("Worktree pull result; result=%s", pull_res)

    match pull_res:
        case Err(NotBareRepoErr()):
            log.error("Cannot find a BARE git repository in the current working directory.")
            exit(ExitCode.ERR_NOT_BARE_REPO)

        case Err(WorktreeCreationErr()):
            log.error("An error occurred while trying to create the new worktree. Please, try again.")
            exit(ExitCode.ERR_WORKTREE)

        case Err(WorktreeAlreadyExistsErr()):
            log.error("A worktree for this branch already exists locally.")
            exit(ExitCode.ERR_WORKTREE)

        case Err(RemoteBranchNotFoundErr()):
            log.error("The branch does not exist on the remote repository.")
            exit(ExitCode.ERR_REMOTE_BRANCH_NOT_FOUND)

        case Err(FetchErr()):
            log.error("Failed to fetch the branch from the remote repository.")
            exit(ExitCode.ERR_FETCH)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok(None):
            log.info("Successfully pulled branch and created worktree; branch_name=%s", branch_name)
            exit(ExitCode.SUCCESS)


@cli.command(name="list")
@click.option("--verbose", "-v", is_flag=True, default=False, help="Show worktree paths alongside names.")
def list_cmd(verbose: bool):
    """List all worktrees in the current bare repository."""

    log = logging.getLogger(__name__)

    list_args = ListArgs(current_working_dir=os.getcwd())

    list_res = list_worktrees(list_args)

    log.debug("Worktree list result; result=%s", list_res)

    match list_res:
        case Err(NotBareRepoErr()):
            log.error("Cannot find a BARE git repository in the current working directory.")
            exit(ExitCode.ERR_NOT_BARE_REPO)

        case Err(_):
            log.fatal("Something has gone horribly wrong. Aborting immediately!")
            exit(ExitCode.ERR_GENERAL)

        case Ok([]):
            click.echo("No worktrees found.")
            exit(ExitCode.SUCCESS)

        case Ok(worktrees):
            col_width = max(len(wt.name) for wt in worktrees) + 2 if verbose else 0
            for wt in worktrees:
                tags: list[str] = []
                if wt.is_prunable:
                    tags.append("[prunable]")
                if wt.has_unmerged_commits:
                    tags.append("[unmerged]")
                tag_str = "  " + " ".join(tags) if tags else ""
                if verbose:
                    click.echo(f"{wt.name:<{col_width}}{wt.path}{tag_str}")
                else:
                    click.echo(f"{wt.name}{tag_str}")
            exit(ExitCode.SUCCESS)


@cli.command()
def switch():
    """
    Execute switch worktree commands.\n
    Commands configurable through `git wt config`.

    Example:\n
        My project has docker, so running `docker compose up -d` spawns containers.\n
        I also need to stop those containers in one branch to start development in another branch, because of container name collisions\n
        What if I can just define a swtich command that I can run while in `feature-branch-X` to stop the containers in `main`?\n
        This command can do just that. Configurable.
    """

    click.echo("NOT IMPLEMENTED, YET!")


def _finish_workspace(result: Result[Report, WorkspaceErr]) -> None:
    log = logging.getLogger(__name__)

    match result:
        case Err(WorkspaceErr(code=code, message=message)):
            log.error("%s", message)
            exit(code)

        case Ok(report):
            click.echo(report.format())
            exit(ExitCode.ERR_WORKSPACE if report.failed else ExitCode.SUCCESS)


_root_option = click.option(
    "--root",
    type=click.Path(path_type=Path),
    default=None,
    help="Workspace root. Default: found from the current folder upward.",
)


@cli.command()
@click.argument("ROOT", type=click.Path(path_type=Path))
@click.argument("URLS", nargs=-1, required=True, type=str)
def init(root: Path, urls: tuple[str, ...]):
    """
    Set up a workspace in ROOT, or add repositories to it.

    Each URL is cloned as a bare repo into ROOT/repos/, and its default branch is linked in ROOT/main/.
    A second run adds only what is missing.
    """
    _finish_workspace(run_init(InitArgs(root=root, urls=urls)))


@cli.command()
@click.argument("TASK_TYPE", metavar="TYPE", type=str)
@click.argument("NUM", type=str)
@click.argument("SLUG", type=str)
@click.argument("REPOS", nargs=-1, type=str)
@_root_option
def task(task_type: str, num: str, slug: str, repos: tuple[str, ...], root: Path | None):
    """
    Start a task: a folder <TYPE>-<NUM>-<SLUG> with one worktree per repo on a new branch.

    TYPE is BUG, STORY, ISSUE, POC, RESEARCH or CHORE. NUM is the ticket number, 00000 without a ticket.
    Without REPOS the task covers every repo of the workspace.
    """
    args = TaskArgs(task_type=task_type, number=num, slug=slug, repos=repos, current_working_dir=os.getcwd(), root=root)
    _finish_workspace(run_task(args))


@cli.command()
@click.argument("TARGET", nargs=-1, required=True, type=str)
@_root_option
def review(target: tuple[str, ...], root: Path | None):
    """
    Create a read-only review folder for a pull request.

    TARGET is a GitHub or Azure DevOps PR link, or REPO BRANCH.
    """
    _finish_workspace(run_review(ReviewArgs(target=target, current_working_dir=os.getcwd(), root=root)))


if __name__ == "__main__":
    cli()
