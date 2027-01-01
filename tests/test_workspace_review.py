import json
import os
import shutil
from pathlib import Path

import pytest
from result import Err, Ok

from src.cmds.workspace import pr_lookup
from src.cmds.workspace.args import InitArgs, ReviewArgs
from src.cmds.workspace.cmd_init import run_init
from src.cmds.workspace.cmd_review import run_review
from src.cmds.workspace.report import Report, Status
from tests.git_helpers import git

BRANCH = "feat/payment"
FOLDER = "PR-REVIEW-00000-feat-payment"
READ_ONLY = "This is a read-only PR review. Do not commit in this worktree."


@pytest.fixture
def workspace(tmp_path: Path, make_origin):
    """A workspace with the repo api, whose origin has the branch feat/payment."""
    api = make_origin("api")
    api.push(BRANCH, "pay.txt")
    root = (tmp_path / "ws").resolve()
    result = run_init(InitArgs(words=(api.url, str(root)), current_working_dir=str(tmp_path)))
    assert isinstance(result, Ok) and not result.ok_value.failed

    return root, api


def _review(root: Path, *target: str) -> Report:
    result = run_review(ReviewArgs(target=target, current_working_dir=str(root)))
    assert isinstance(result, Ok), result

    return result.ok_value


def _fake_tool(monkeypatch: pytest.MonkeyPatch, answer: dict) -> list[list[str]]:
    """Replace `gh` and `az`; returns the commands that were run."""
    commands: list[list[str]] = []

    def run(command: list[str]):
        commands.append(command)
        return Ok(json.dumps(answer))

    monkeypatch.setattr(pr_lookup, "_run_tool", run)

    return commands


def test_repo_and_branch_twice_moves_the_worktree_forward_only(workspace) -> None:
    root, api = workspace

    report = _review(root, "api", BRANCH)

    folder = root / FOLDER
    assert report.rows[0].status is Status.PULLED
    assert os.readlink(folder / "api") == "../repos/api/feat-payment"
    assert git(folder / "api", "branch", "--show-current") == BRANCH
    guide = (folder / "AGENTS.md").read_text()
    assert guide.endswith(f"{READ_ONLY}\n")

    newer = api.push(BRANCH, "fix.txt")
    report = _review(root, "api", BRANCH)

    assert report.rows[0].status is Status.REUSED
    assert git(folder / "api", "rev-parse", "HEAD") == newer
    assert (folder / "AGENTS.md").read_text() == guide


def test_missing_branch_is_not_matched_by_a_longer_name(workspace) -> None:
    root, api = workspace
    api.push("team/hotfix", "h.txt")

    report = _review(root, "api", "hotfix")

    assert report.rows[0].status is Status.FAILED
    assert report.rows[0].reason == "source branch not on origin"
    assert not (root / "PR-REVIEW-00000-hotfix" / "api").exists()


def test_rewritten_branch_never_shows_the_old_local_copy(workspace) -> None:
    root, api = workspace
    _review(root, "api", BRANCH)
    (root / FOLDER / "api").unlink()
    git(root / "repos" / "api", "worktree", "remove", "feat-payment")
    git(api.source, "checkout", "-q", BRANCH)
    git(api.source, "commit", "-q", "--amend", "-m", "rewritten")
    git(api.source, "push", "-q", "--force", "origin", BRANCH)

    report = _review(root, "api", BRANCH)

    assert report.rows[0].status is Status.FAILED
    assert not (root / FOLDER / "api").exists()


def test_pr_link_names_the_folder_from_the_title_and_refuses_a_second_one(workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    root, _ = workspace
    url = "https://github.com/acme/API/pull/7"
    answer = {"headRefName": BRANCH, "title": "Fix: payment/timeout (again)!", "isCrossRepository": False}
    commands = _fake_tool(monkeypatch, answer)

    report = _review(root, url)

    folder = root / "PR-REVIEW-7-fix-payment-timeout-again"
    assert report.rows[0].status is Status.PULLED
    assert git(folder / "api", "branch", "--show-current") == BRANCH
    assert commands == [["gh", "pr", "view", url, "--json", "headRefName,title,isCrossRepository"]]

    _fake_tool(monkeypatch, answer | {"title": "Another title"})
    result = run_review(ReviewArgs(target=(url,), current_working_dir=str(root)))

    assert isinstance(result, Err)
    assert folder.name in result.err_value.message
    assert not (root / "PR-REVIEW-7-another-title").exists()


def test_azure_devops_link(workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    root, _ = workspace
    commands = _fake_tool(monkeypatch, {"sourceRefName": f"refs/heads/{BRANCH}", "title": "Payment", "forkSource": None})

    report = _review(root, "https://dev.azure.com/acme/shop/_git/api/pullrequest/42?_a=files")

    assert report.rows[0].status is Status.PULLED
    assert (root / "PR-REVIEW-42-payment" / "api").is_symlink()
    assert commands[0][:8] == ["az", "repos", "pr", "show", "--id", "42", "--organization", "https://dev.azure.com/acme"]


@pytest.mark.parametrize(
    "url, answer",
    [
        ("https://github.com/acme/api/pull/9", {"headRefName": BRANCH, "title": "t", "isCrossRepository": True}),
        ("https://dev.azure.com/acme/shop/_git/api/pullrequest/9", {"sourceRefName": "refs/heads/x", "title": "t", "forkSource": {}}),
    ],
)
def test_fork_pr_is_refused(workspace, monkeypatch: pytest.MonkeyPatch, url: str, answer: dict) -> None:
    root, _ = workspace
    _fake_tool(monkeypatch, answer)
    before = sorted(root.iterdir())

    result = run_review(ReviewArgs(target=(url,), current_working_dir=str(root)))

    assert isinstance(result, Err)
    assert "fork" in result.err_value.message
    assert sorted(root.iterdir()) == before


def test_missing_host_tool_is_reported(workspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, _ = workspace
    only_git = tmp_path / "bin"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(only_git))

    result = run_review(ReviewArgs(target=("https://github.com/acme/api/pull/1",), current_working_dir=str(root)))

    assert isinstance(result, Err)
    assert "cannot run gh" in result.err_value.message


def test_outside_a_workspace_is_refused(tmp_path: Path) -> None:
    result = run_review(ReviewArgs(target=("api", BRANCH), current_working_dir=str(tmp_path)))

    assert isinstance(result, Err)
    assert "workspace" in result.err_value.message
