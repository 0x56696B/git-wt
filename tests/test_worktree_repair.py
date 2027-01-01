"""Half-made and missing worktrees are made again; finished and locked ones stay."""

import fcntl
import os
import resource
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import chdir, contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
from click.testing import CliRunner, Result
from result import Ok

from src.cmds.add.args_add import AddArgs
from src.cmds.add.cmd_add import add_worktree
from src.cmds.pull.args_pull import PullArgs
from src.cmds.pull.cmd_pull import pull_worktree
from src.cmds.workspace.args import InitArgs
from src.cmds.workspace.cmd_init import run_init
from src.exit_codes import ExitCode
from src.main import cli
from tests.git_helpers import git

BRANCH = "feat/payment"
COMMANDS = ("init", "task", "review", "add", "pull")
BIG_SIZE = 1_000_000  # compresses to almost nothing, so only a checkout writes this much
FILE_SIZE_LIMIT = 100_000


@dataclass()
class Scenario:
    command: str
    args: tuple[str, ...]
    cwd: Path
    bare: Path
    branch: str
    link: Path | None = None

    @property
    def worktree(self) -> Path:
        return self.bare / self.branch.replace("/", "-")

    @property
    def admin(self) -> Path:
        return self.bare / "worktrees" / self.worktree.name

    @property
    def error_code(self) -> ExitCode:
        return ExitCode.ERR_WORKTREE if self.command in ("add", "pull") else ExitCode.ERR_WORKSPACE

    @property
    def busy_code(self) -> ExitCode:
        """task and review refuse a busy repo before they make their folder."""
        return ExitCode.ERR_WORKSPACE_REFUSED if self.command in ("task", "review") else self.error_code

    def run(self) -> Result:
        with chdir(self.cwd):
            return CliRunner().invoke(cli, list(self.args))


@pytest.fixture
def workspace(tmp_path: Path, make_origin):
    """A workspace with the repo api. Its origin also has feat/payment, which the bare repo has not fetched."""
    api = make_origin("api")
    api.push("main", "big.bin", "x" * BIG_SIZE)
    root = (tmp_path / "ws").resolve()
    result = run_init(InitArgs(words=(api.url, str(root)), current_working_dir=str(tmp_path)))
    assert isinstance(result, Ok) and not result.ok_value.failed
    api.push(BRANCH, "pay.txt")
    (root / "main" / "api" / "local.cfg").write_text("local\n")

    return root, api


def _scenario(root: Path, url: str, command: str) -> Scenario:
    bare = root / "repos" / "api"
    match command:
        case "init":
            return Scenario(command, ("init", url, str(root)), root.parent, bare, "main", root / "main" / "api")
        case "task":
            args = ("task", "story", "123", "add-login", "api", "--root", str(root))
            return Scenario(command, args, root, bare, "feat-123-add-login", root / "STORY-123-add-login" / "api")
        case "review":
            args = ("review", "api", BRANCH, "--root", str(root))
            return Scenario(command, args, root, bare, BRANCH, root / "PR-REVIEW-00000-feat-payment" / "api")
        case "add":
            return Scenario(command, ("add", "feat-x", "main"), bare, bare, "feat-x")
        case _:
            return Scenario(command, ("pull", BRANCH), bare, bare, BRANCH)


def _made(workspace, command: str) -> Scenario:
    """The worktree of command, finished, with a local commit on its branch and a file of the user."""
    root, origin = workspace
    scenario = _scenario(root, origin.url, command)
    result = scenario.run()
    assert result.exit_code == ExitCode.SUCCESS, result.output
    assert not _repaired(result)
    git(scenario.worktree, "commit", "-q", "--allow-empty", "-m", "local")
    (scenario.worktree / "stray.txt").write_text("mine\n")

    return scenario


def _damage(scenario: Scenario, damage: str) -> None:
    if damage == "deleted":
        shutil.rmtree(scenario.worktree)
        return

    # As a stopped checkout leaves it: no index, files missing or cut short, and no link yet
    (scenario.admin / "index").unlink()
    (scenario.worktree / "README.md").write_text("")
    (scenario.worktree / "big.bin").unlink()
    if scenario.link:
        scenario.link.unlink()


def _repaired(result: Result) -> bool:
    return any(line.split()[:1] == ["repaired"] for line in result.stdout.splitlines())


def _assert_complete(scenario: Scenario) -> None:
    assert git(scenario.worktree, "status", "--porcelain") == ""
    assert (scenario.worktree / "big.bin").stat().st_size == BIG_SIZE
    if scenario.link:
        assert scenario.link.resolve() == scenario.worktree


def _assert_removed(scenario: Scenario) -> None:
    assert not os.path.lexists(scenario.worktree)
    assert not scenario.admin.exists()


def _local_branch(scenario: Scenario) -> str:
    return git(scenario.bare, "for-each-ref", "--format=%(objectname)", f"refs/heads/{scenario.branch}")


@pytest.mark.parametrize("damage", ["half-made", "deleted"])
@pytest.mark.parametrize("command", COMMANDS)
def test_half_made_or_missing_worktree_is_made_again(workspace, command: str, damage: str) -> None:
    scenario = _made(workspace, command)
    head = git(scenario.worktree, "rev-parse", "HEAD")
    _damage(scenario, damage)

    result = scenario.run()

    assert result.exit_code == ExitCode.SUCCESS, result.output
    assert _repaired(result), result.output
    _assert_complete(scenario)
    assert git(scenario.worktree, "rev-parse", "HEAD") == head  # the existing branch is used
    assert not (scenario.worktree / "stray.txt").exists()
    if command in ("task", "add"):
        assert (scenario.worktree / "local.cfg").read_text() == "local\n"


@pytest.mark.parametrize("command", COMMANDS)
def test_finished_worktree_is_not_removed(workspace, command: str) -> None:
    scenario = _made(workspace, command)
    (scenario.worktree / "README.md").write_text("edited\n")

    result = scenario.run()

    assert not _repaired(result), result.output
    assert (scenario.worktree / "stray.txt").read_text() == "mine\n"
    assert (scenario.worktree / "README.md").read_text() == "edited\n"
    if command not in ("add", "pull"):
        assert result.exit_code == ExitCode.SUCCESS, result.output


def test_finished_worktree_of_an_empty_tree_is_not_removed(workspace) -> None:
    root, origin = workspace
    git(origin.source, "checkout", "-q", "--orphan", "empty")
    git(origin.source, "rm", "-rfq", ".")
    git(origin.source, "commit", "-q", "--allow-empty", "-m", "empty")
    git(origin.source, "push", "-q", "origin", "empty")
    scenario = Scenario("review", ("review", "api", "empty", "--root", str(root)), root, root / "repos" / "api", "empty")
    first = scenario.run()
    assert first.exit_code == ExitCode.SUCCESS, first.output
    (scenario.worktree / "stray.txt").write_text("mine\n")

    result = scenario.run()

    assert result.exit_code == ExitCode.SUCCESS, result.output
    assert not _repaired(result), result.output
    assert (scenario.worktree / "stray.txt").read_text() == "mine\n"


@pytest.mark.parametrize("damage", ["half-made", "deleted"])
@pytest.mark.parametrize("command", COMMANDS)
def test_locked_worktree_is_not_removed(workspace, command: str, damage: str, caplog: pytest.LogCaptureFixture) -> None:
    scenario = _made(workspace, command)
    git(scenario.bare, "worktree", "lock", str(scenario.worktree))
    _damage(scenario, damage)

    result = scenario.run()

    assert result.exit_code == scenario.error_code, result.output
    assert "is locked" in result.output + caplog.text
    assert (scenario.admin / "locked").exists()
    if damage == "half-made":
        assert (scenario.worktree / "stray.txt").exists()
    else:
        assert not scenario.worktree.exists()


@contextmanager
def _other_run(bare: Path) -> Iterator[None]:
    """Hold the guard of the bare repo, as a run that makes a worktree does."""
    descriptor = os.open(bare, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(descriptor)


@pytest.mark.parametrize("command", COMMANDS)
def test_second_run_changes_nothing_while_another_works(workspace, command: str, caplog: pytest.LogCaptureFixture) -> None:
    scenario = _made(workspace, command)
    _damage(scenario, "half-made")

    with _other_run(scenario.bare):
        result = scenario.run()

    assert result.exit_code == scenario.busy_code, result.output
    assert "another git-wt run" in result.output + caplog.text
    assert (scenario.worktree / "stray.txt").exists()
    assert not (scenario.admin / "index").exists()
    assert scenario.link is None or not os.path.lexists(scenario.link)

    # The first run ended: nothing blocks the next one
    result = scenario.run()
    assert result.exit_code == ExitCode.SUCCESS, result.output
    assert _repaired(result), result.output


def _run_with_file_size_limit(scenario: Scenario, home: Path) -> subprocess.CompletedProcess[str]:
    """The CLI in its own process, where a write past the limit fails with `File too large`."""
    return subprocess.run(
        [sys.executable, "-m", "src.main", *scenario.args],
        cwd=scenario.cwd,
        env={**os.environ, "HOME": str(home), "PYTHONPATH": str(Path(__file__).parents[1]), "PYTHONDONTWRITEBYTECODE": "1"},
        preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_SIZE_LIMIT, FILE_SIZE_LIMIT)),
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("command", COMMANDS)
def test_failed_checkout_leaves_nothing_and_the_next_run_succeeds(workspace, tmp_path: Path, command: str) -> None:
    root, origin = workspace
    # init makes a worktree only in a workspace that does not have the repo yet
    scenario = _scenario(tmp_path / "fresh" if command == "init" else root, origin.url, command)

    failed = _run_with_file_size_limit(scenario, tmp_path)

    assert failed.returncode != 0, failed.stdout + failed.stderr
    _assert_removed(scenario)
    if command == "init":
        assert _local_branch(scenario), "main was not made by the worktree step"
    else:
        assert not _local_branch(scenario)

    result = scenario.run()

    assert result.exit_code == ExitCode.SUCCESS, result.output
    _assert_complete(scenario)


@pytest.mark.parametrize("command", ["review", "pull"])
def test_failed_checkout_keeps_a_branch_that_existed(workspace, tmp_path: Path, command: str) -> None:
    root, origin = workspace
    scenario = _scenario(root, origin.url, command)
    git(scenario.bare, "fetch", "-q", "origin", f"{BRANCH}:{BRANCH}")
    tip = _local_branch(scenario)

    failed = _run_with_file_size_limit(scenario, tmp_path)

    assert failed.returncode != 0, failed.stdout + failed.stderr
    _assert_removed(scenario)
    assert _local_branch(scenario) == tip

    result = scenario.run()

    assert result.exit_code == ExitCode.SUCCESS, result.output
    _assert_complete(scenario)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
@pytest.mark.parametrize(("command", "on_origin"), [("add", False), ("task", False), ("task", True)])
def test_failed_copy_removes_the_new_worktree_and_branch(workspace, command: str, on_origin: bool) -> None:
    root, origin = workspace
    scenario = _scenario(root, origin.url, command)
    if on_origin:
        origin.push(scenario.branch, "task.txt")

    unreadable = root / "main" / "api" / "local.cfg"
    unreadable.chmod(0)

    failed = scenario.run()

    assert failed.exit_code == ExitCode.ERR_WORKSPACE, failed.output
    _assert_removed(scenario)
    assert not _local_branch(scenario)

    unreadable.chmod(0o644)
    result = scenario.run()

    assert result.exit_code == ExitCode.SUCCESS, result.output
    assert (scenario.worktree / "local.cfg").read_text() == "local\n"


def test_add_and_pull_return_whether_they_repaired(workspace) -> None:
    bare = workspace[0] / "repos" / "api"
    pull_args = PullArgs(branch_name=BRANCH, current_working_dir=str(bare))

    with chdir(bare):
        assert add_worktree(AddArgs("feat-x", "main")) == Ok(False)
        assert pull_worktree(pull_args) == Ok(False)
        shutil.rmtree(bare / "feat-x")
        shutil.rmtree(bare / "feat-payment")
        assert add_worktree(AddArgs("feat-x", "main")) == Ok(True)
        assert pull_worktree(pull_args) == Ok(True)


@pytest.mark.parametrize("command", COMMANDS)
def test_failed_repair_keeps_the_entry_and_the_next_run_repairs(workspace, tmp_path: Path, command: str) -> None:
    # The origin holds big.bin, so a repair must write past the file size limit
    scenario = _made(workspace, command)
    _damage(scenario, "half-made")

    failed = _run_with_file_size_limit(scenario, tmp_path)

    assert failed.returncode != 0
    assert scenario.admin.exists()
    assert not os.path.lexists(scenario.worktree)

    result = scenario.run()

    assert _repaired(result), result.output
    _assert_complete(scenario)


@pytest.mark.parametrize("command", ["task", "review"])
def test_a_busy_repo_leaves_no_new_folder(workspace, command: str) -> None:
    root, _ = workspace
    scenario = _scenario(root, "", command)
    before = sorted(root.iterdir())

    with _other_run(scenario.bare):
        result = scenario.run()

    assert result.exit_code != ExitCode.SUCCESS
    assert sorted(root.iterdir()) == before
