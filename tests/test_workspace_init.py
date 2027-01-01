import os
from pathlib import Path

import pytest
from click.testing import CliRunner
from result import Err, Ok

from src.cmds.workspace.args import InitArgs
from src.cmds.workspace.cmd_init import run_init
from src.cmds.workspace.report import Report, Status
from src.exit_codes import ExitCode
from src.main import cli
from tests import git_helpers
from tests.git_helpers import git


def _run(cwd: Path, *words: str) -> Report:
    result = run_init(InitArgs(words=words, current_working_dir=str(cwd)))
    assert isinstance(result, Ok), result
    return result.ok_value


def _init(root: Path, *urls: str) -> Report:
    """`git wt init <url>... <root>`"""
    return _run(root.parent, *urls, str(root))


def _statuses(report: Report) -> dict[str, Status]:
    return {row.repo: row.status for row in report.rows}


def _assert_repo(root: Path, name: str) -> None:
    assert git(root / "repos" / name, "rev-parse", "--is-bare-repository") == "true"
    assert os.readlink(root / "main" / name) == f"../repos/{name}/main"
    assert (root / "main" / name / "README.md").read_text() == f"# {name}\n"


def test_fresh_workspace_has_bare_repos_main_links_and_guide(tmp_path: Path, make_origin) -> None:
    api, web = make_origin("api"), make_origin("web")
    root = tmp_path / "ws"

    report = _init(root, api.url, web.url)

    assert _statuses(report) == {"api": Status.CREATED, "web": Status.CREATED}
    _assert_repo(root, "api")
    _assert_repo(root, "web")
    assert (root / "AGENTS.md").read_text().startswith("# Workspace Guide for AI Agents")


def test_one_url_without_a_path_makes_a_workspace_named_after_the_repo(tmp_path: Path, make_origin) -> None:
    api = make_origin("api")
    projects = tmp_path / "projects"
    projects.mkdir()

    report = _run(projects, api.url)

    assert _statuses(report) == {"api": Status.CREATED}
    assert [entry.name for entry in projects.iterdir()] == ["api"]
    _assert_repo(projects / "api", "api")
    assert (projects / "api" / "AGENTS.md").is_file()
    assert _statuses(_run(projects, api.url)) == {"api": Status.REUSED}


def test_without_a_path_inside_a_workspace_the_repos_are_added_to_it(tmp_path: Path, make_origin) -> None:
    api, web, docs = make_origin("api"), make_origin("web"), make_origin("docs")
    root = tmp_path / "ws"
    _init(root, api.url)
    inside = root / "main" / "api" / "sub"

    # the last word is a URL, so there is no path
    report = _run(inside, f"file://{web.url}", f"file://{docs.url}")

    assert _statuses(report) == {"web": Status.CREATED, "docs": Status.CREATED}
    _assert_repo(root, "web")
    _assert_repo(root, "docs")
    assert [entry.name for entry in inside.iterdir()] == ["tracked.txt"]


def test_several_urls_without_a_path_outside_a_workspace_are_refused(tmp_path: Path) -> None:
    cwd = tmp_path / "projects"
    cwd.mkdir()

    result = run_init(InitArgs(words=("git@host.invalid:acme/api.git", "git@host.invalid:acme/web.git"), current_working_dir=str(cwd)))

    assert isinstance(result, Err)
    assert result.err_value.code == ExitCode.ERR_WORKSPACE_REFUSED
    assert "git wt init <url>... <path>" in result.err_value.message
    assert not any(cwd.iterdir())


@pytest.mark.parametrize("path, root", [("nested/ws", "nested/ws"), (".", ".")])
def test_the_last_word_is_a_path_relative_to_the_current_folder(tmp_path: Path, make_origin, path: str, root: str) -> None:
    api = make_origin("api")
    cwd = tmp_path / "projects"
    cwd.mkdir()

    _run(cwd, api.url, path)

    _assert_repo(cwd / root, "api")


@pytest.mark.parametrize("command", ["init", "clone"])
def test_clone_and_init_are_the_same_command(tmp_path: Path, make_origin, monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    api = make_origin("api")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(cli, [command, api.url])

    assert result.exit_code == ExitCode.SUCCESS, result.output
    root = tmp_path.resolve() / "api"
    _assert_repo(root, "api")
    assert not (root / "HEAD").exists()  # a workspace, not the bare repo of the old `clone`
    assert f"created      api  {root / 'repos' / 'api' / 'main'}  main" in result.output


def test_new_url_adds_only_that_repo(tmp_path: Path, make_origin) -> None:
    api, docs = make_origin("api"), make_origin("docs")
    root = tmp_path / "ws"
    _init(root, api.url)
    (root / "AGENTS.md").write_text("my notes\n")
    head = git(root / "main" / "api", "rev-parse", "HEAD")
    api.push("main", "later.txt")

    report = _init(root, docs.url)

    assert _statuses(report) == {"docs": Status.CREATED}
    assert (root / "main" / "docs" / "README.md").is_file()
    assert git(root / "main" / "api", "rev-parse", "HEAD") == head
    assert (root / "AGENTS.md").read_text() == "my notes\n"


def test_failed_repo_stops_the_run_and_a_rerun_adds_only_the_missing(tmp_path: Path, make_origin) -> None:
    api, web = make_origin("api"), make_origin("web")
    missing = str(tmp_path / "origins" / "mid.git")
    root = tmp_path / "ws"

    report = _init(root, api.url, missing, web.url)

    assert [row.status for row in report.rows] == [Status.CREATED, Status.FAILED, Status.NOT_STARTED]
    assert report.rows[1].reason  # the git error
    assert "done: api; failed: mid; not started: web" in report.format()
    assert not (root / "repos" / "web").exists()
    assert not (root / "main" / "mid").exists()

    head = git(root / "main" / "api", "rev-parse", "HEAD")
    api.push("main", "later.txt")
    make_origin("mid")

    report = _init(root, api.url, missing, web.url)

    assert _statuses(report) == {"api": Status.REUSED, "mid": Status.CREATED, "web": Status.CREATED}
    assert git(root / "main" / "api", "rev-parse", "HEAD") == head


def test_interrupted_run_gets_only_the_missing_worktree_and_link(tmp_path: Path, make_origin) -> None:
    api = make_origin("api")
    root = tmp_path / "ws"
    _init(root, api.url)
    (root / "main" / "api").unlink()
    git(root / "repos" / "api", "worktree", "remove", "main")

    report = _init(root, api.url)

    assert _statuses(report) == {"api": Status.CREATED}
    assert (root / "main" / "api" / "README.md").is_file()


def test_same_name_with_another_address_fails(tmp_path: Path, make_origin) -> None:
    api = make_origin("api")
    other = git_helpers.make_origin(tmp_path / "other", "api")
    root = tmp_path / "ws"
    _init(root, api.url)

    report = _init(root, other.url)

    assert report.rows[0].status is Status.FAILED
    assert api.url in report.rows[0].reason
    assert git(root / "repos" / "api", "config", "--get", "remote.origin.url") == api.url


def test_refuses_a_folder_that_is_not_a_workspace(tmp_path: Path, make_origin) -> None:
    api = make_origin("api")
    root = tmp_path / "ws"
    root.mkdir()
    (root / "notes.txt").write_text("keep")

    result = run_init(InitArgs(words=(api.url, str(root)), current_working_dir=str(tmp_path)))

    assert isinstance(result, Err)
    assert result.err_value.code == ExitCode.ERR_WORKSPACE_REFUSED
    assert [entry.name for entry in root.iterdir()] == ["notes.txt"]


def test_refuses_two_urls_with_one_repo_name_before_any_change(tmp_path: Path, make_origin) -> None:
    api = make_origin("api")
    other = git_helpers.make_origin(tmp_path / "other", "api")
    root = tmp_path / "ws"

    result = run_init(InitArgs(words=(api.url, other.url, str(root)), current_working_dir=str(tmp_path)))

    assert isinstance(result, Err)
    assert not root.exists()
