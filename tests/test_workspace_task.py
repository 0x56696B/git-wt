import os
from pathlib import Path

import pytest
from click.testing import CliRunner
from result import Err, Ok

from src.cmds.workspace.args import InitArgs, TaskArgs
from src.cmds.workspace.cmd_init import run_init
from src.cmds.workspace.cmd_task import run_task
from src.cmds.workspace.report import Report, Status
from src.exit_codes import ExitCode
from src.main import cli
from tests.git_helpers import git

BRANCH = "feat-123-add-login"
FOLDER = "STORY-123-add-login"


@pytest.fixture
def workspace(tmp_path: Path, make_origin):
    """A workspace with the repos api, docs and web, and their origins."""
    origins = {name: make_origin(name) for name in ("api", "docs", "web")}
    root = (tmp_path / "ws").resolve()
    result = run_init(InitArgs(words=(*(origin.url for origin in origins.values()), str(root)), current_working_dir=str(tmp_path)))
    assert isinstance(result, Ok) and not result.ok_value.failed

    return root, origins


def _args(root: Path, *repos: str, task_type: str = "story", number: str = "123", slug: str = "add-login") -> TaskArgs:
    return TaskArgs(task_type=task_type, number=number, slug=slug, repos=repos, current_working_dir=str(root))


def _task(root: Path, *repos: str, **kwargs) -> Report:
    result = run_task(_args(root, *repos, **kwargs))
    assert isinstance(result, Ok), result

    return result.ok_value


def _statuses(report: Report) -> dict[str, Status]:
    return {row.repo: row.status for row in report.rows}


def _snapshot(root: Path) -> dict[str, str]:
    """Links, branches and files of the workspace, without git internals."""
    entries = {}
    for path in root.rglob("*"):
        relative = str(path.relative_to(root))
        if "/worktrees/" in relative or path.name in ("objects", "FETCH_HEAD", "ORIG_HEAD"):
            continue
        if path.is_symlink():
            entries[relative] = os.readlink(path)
        elif path.is_file() and "objects" not in path.parts:
            entries[relative] = path.read_bytes().decode("latin-1")

    return entries


def test_without_repos_every_repo_gets_a_new_branch_from_the_newest_default(workspace) -> None:
    root, origins = workspace
    newest = origins["api"].push("main", "newest.txt")

    report = _task(root)

    assert _statuses(report) == {"api": Status.CREATED, "docs": Status.CREATED, "web": Status.CREATED}
    folder = root / FOLDER
    assert folder.is_dir() and not folder.is_symlink()
    for name in ("api", "docs", "web"):
        assert os.readlink(folder / name) == f"../repos/{name}/{BRANCH}"
        assert git(folder / name, "branch", "--show-current") == BRANCH
    assert git(folder / "api", "rev-parse", "HEAD") == newest
    guide = (folder / "AGENTS.md").read_text()
    assert f"on branch `{BRANCH}`" in guide
    assert "- `api/`\n- `docs/`\n- `web/`\n" in guide


def test_named_repos_only(workspace) -> None:
    root, _ = workspace

    report = _task(root, "api", "web")

    assert _statuses(report) == {"api": Status.CREATED, "web": Status.CREATED}
    assert sorted(entry.name for entry in (root / FOLDER).iterdir()) == ["AGENTS.md", "api", "web"]
    assert not (root / "repos" / "docs" / BRANCH).exists()
    assert "docs" not in (root / FOLDER / "AGENTS.md").read_text()


def test_rerun_reuses_and_changes_nothing(workspace) -> None:
    root, _ = workspace
    (root / "main" / "api" / "local.cfg").write_text("port=1\n")
    _task(root, "api", "web")
    (root / FOLDER / "api" / "local.cfg").unlink()  # removed on purpose; a finished task stays finished
    before = _snapshot(root)

    report = _task(root, "api", "web")

    assert _statuses(report) == {"api": Status.REUSED, "web": Status.REUSED}
    assert _snapshot(root) == before


def test_later_repo_adds_agents_lines_and_keeps_the_existing_ones(workspace) -> None:
    root, _ = workspace
    _task(root, "api")
    guide = root / FOLDER / "AGENTS.md"
    guide.write_text(guide.read_text() + "\n## Notes\n\n- remember the token rotation\n")
    old_lines = guide.read_text().splitlines()

    _task(root, "web")

    new_lines = guide.read_text().splitlines()
    remaining = iter(new_lines)
    assert all(line in remaining for line in old_lines), "an old line was changed, moved or removed"
    assert new_lines[new_lines.index("- `api/`") + 1] == "- `web/`"
    read_web = "Read `web/AGENTS.md` before you do any work in a repo, when that file exists."
    assert new_lines[new_lines.index(read_web) - 1].startswith("Read `api/AGENTS.md`")
    assert len(new_lines) == len(old_lines) + 2


def test_branch_on_origin_is_pulled_with_the_ignored_files(workspace) -> None:
    root, origins = workspace
    pushed = origins["api"].push(BRANCH, "started.txt")
    (root / "main" / "api" / "local.cfg").write_text("port=1\n")

    report = _task(root, "api")

    assert _statuses(report) == {"api": Status.PULLED}
    assert git(root / FOLDER / "api", "rev-parse", "HEAD") == pushed
    assert (root / FOLDER / "api" / "local.cfg").read_text() == "port=1\n"


def test_local_branch_without_worktree_fails_and_stops(workspace) -> None:
    root, _ = workspace
    git(root / "repos" / "api", "branch", BRANCH, "main")

    report = _task(root)

    assert [row.status for row in report.rows] == [Status.FAILED, Status.NOT_STARTED, Status.NOT_STARTED]
    assert BRANCH in report.rows[0].reason
    assert "without a worktree" in report.rows[0].reason
    assert not (root / FOLDER / "api").exists()
    assert not (root / "repos" / "docs" / BRANCH).exists()


def test_another_folder_for_the_same_ticket_is_refused(workspace) -> None:
    root, _ = workspace
    _task(root, "api")
    before = _snapshot(root)

    result = run_task(_args(root, "web", slug="other-words"))

    assert isinstance(result, Err)
    assert FOLDER in result.err_value.message
    assert not (root / "STORY-123-other-words").exists()
    assert _snapshot(root) == before


def test_tickets_without_a_number_may_have_many_folders(workspace) -> None:
    root, _ = workspace
    _task(root, "api", task_type="chore", number="00000", slug="one")

    report = _task(root, "api", task_type="chore", number="00000", slug="two")

    assert report.rows[0].branch == "chore-two"
    assert (root / "CHORE-00000-two" / "api").is_symlink()


@pytest.mark.parametrize(
    "kwargs, repos",
    [
        ({"task_type": "feature"}, ()),
        ({"number": "12a"}, ()),
        ({"slug": "Add Login"}, ()),
        ({"slug": "add/login"}, ()),
        ({"slug": ""}, ()),
        ({}, ("api", "nope")),
    ],
)
def test_bad_input_is_refused_before_any_change(workspace, kwargs, repos) -> None:
    root, _ = workspace
    before = sorted(root.iterdir())

    result = run_task(_args(root, *repos, **kwargs))

    assert isinstance(result, Err)
    assert result.err_value.code == ExitCode.ERR_WORKSPACE_REFUSED
    assert sorted(root.iterdir()) == before
    assert not (root / "repos" / "api" / BRANCH).exists()


def test_broken_repo_entry_refuses_a_task_for_all_repos_only(workspace) -> None:
    root, _ = workspace
    (root / "repos" / "junk").mkdir()
    (root / "repos" / "junk" / "file").write_text("x")

    result = run_task(_args(root))

    assert isinstance(result, Err)
    assert "junk" in result.err_value.message
    assert _statuses(_task(root, "api")) == {"api": Status.CREATED}


def test_real_folder_at_the_link_path_is_not_replaced(workspace) -> None:
    root, _ = workspace
    (root / FOLDER / "api").mkdir(parents=True)
    (root / FOLDER / "api" / "mine.txt").write_text("keep")

    report = _task(root, "api")

    assert _statuses(report) == {"api": Status.FAILED}
    assert (root / FOLDER / "api" / "mine.txt").read_text() == "keep"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_failed_copy_fails_the_repo_and_a_rerun_finishes_it(workspace) -> None:
    root, _ = workspace
    cache = root / "main" / "api" / "cache"
    cache.mkdir()
    (cache / "readable").write_text("one\n")
    (cache / "locked").write_text("two\n")
    (cache / "locked").chmod(0)

    report = _task(root, "api")

    assert _statuses(report) == {"api": Status.FAILED}
    assert "copying ignored files failed" in report.rows[0].reason
    assert not (root / FOLDER / "api").exists()

    copied = root / "repos" / "api" / BRANCH / "cache"
    (copied / "readable").write_text("edited\n")  # the rerun must not overwrite it
    (cache / "locked").chmod(0o644)
    report = _task(root, "api")

    assert _statuses(report) == {"api": Status.REUSED}
    assert (copied / "locked").read_text() == "two\n"
    assert (copied / "readable").read_text() == "edited\n"


class TestTaskCommand:
    def test_finds_the_workspace_from_a_sub_folder(self, workspace, monkeypatch: pytest.MonkeyPatch) -> None:
        root, _ = workspace
        monkeypatch.chdir(root / "main" / "web")

        result = CliRunner().invoke(cli, ["task", "story", "123", "add-login", "api"])

        assert result.exit_code == ExitCode.SUCCESS, result.output
        assert f"created      api  {root / 'repos' / 'api' / BRANCH}  {BRANCH}" in result.output

    def test_failed_repo_exits_non_zero_with_the_report(self, workspace) -> None:
        root, _ = workspace
        git(root / "repos" / "api", "branch", BRANCH, "main")

        result = CliRunner().invoke(cli, ["task", "story", "123", "add-login", "--root", str(root)])

        assert result.exit_code == ExitCode.ERR_WORKSPACE
        assert "failed: api; not started: docs, web" in result.output
