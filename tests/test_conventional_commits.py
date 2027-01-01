"""The CI commit check and the release bump, run the way the workflows run them."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.git_helpers import git

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / ".github" / "scripts" / "conventional_commits.py"


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    return path


def commit(repo, message, tag=None):
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    if tag:
        git(repo, "tag", "-a", tag, "-m", tag)
    return git(repo, "rev-parse", "HEAD")


def run(repo, command, **env):
    return subprocess.run([sys.executable, SCRIPT, command], cwd=repo, env=os.environ | env, capture_output=True, text=True)


def check(repo, event_name, event):
    path = repo.parent / "event.json"
    path.write_text(json.dumps(event))
    return run(repo, "check", GITHUB_EVENT_NAME=event_name, GITHUB_EVENT_PATH=str(path))


@pytest.mark.parametrize(
    ("messages", "version"),
    [
        (["fix: a", "docs: b"], "1.4.3"),
        (["feat(list): a", "fix: b"], "1.5.0"),
        (["refactor: a\n\nBREAKING CHANGE: b", "feat: c"], "2.0.0"),
        (["fix(api)!: a", "fix: b"], "2.0.0"),
    ],
)
def test_bump_scans_every_commit_since_the_last_release(repo, messages, version):
    commit(repo, "feat!: released already", tag="v1.4.2")
    for message in messages:
        commit(repo, message)
    git(repo, "tag", "v9.0.0-rc1")

    assert run(repo, "next-version").stdout == f"version={version}\n"


def test_bump_without_a_release_tag_scans_the_whole_history(repo):
    commit(repo, "feat: a")
    commit(repo, "fix: b")

    assert run(repo, "next-version").stdout == "version=0.1.0\n"


def test_release_stops_when_the_tag_exists(repo):
    commit(repo, "feat: a", tag="v1.0.0")
    git(repo, "checkout", "-q", "-b", "other")
    commit(repo, "fix: b", tag="v1.0.1")
    git(repo, "checkout", "-q", "main")
    commit(repo, "fix: c")

    result = run(repo, "next-version")

    assert (result.returncode, result.stdout) == (1, "")
    assert "v1.0.1 already exists" in result.stderr


def test_release_stops_when_head_is_already_released(repo):
    commit(repo, "feat: a", tag="v1.0.0")

    result = run(repo, "next-version")

    assert (result.returncode, result.stdout) == (1, "")
    assert "v1.0.0" in result.stderr


@pytest.mark.parametrize(
    ("messages", "title", "body", "passes"),
    [
        (["feat(list): add it", "fix: x"], "feat: add it", None, True),
        (["Add it", "fix: x"], "feat: add it", "", False),
        (["feat: Add it"], "feat: add it", "", False),
        (["feat: add it."], "feat: add it", "", False),
        (["feat: " + "x" * 67], "feat: add it", "", False),
        (["feat: add it\nno blank line"], "feat: add it", "", False),
        (["fix: x"], "Fix x", "", False),
        (["feat!: drop it"], "feat: drop it", "", False),
        (["feat: x\n\nBREAKING CHANGE: y"], "feat: x", None, False),
        (["feat!: drop it"], "feat!: drop it", "", True),
        (["feat!: drop it"], "feat: drop it", "notes\r\n\r\nBREAKING CHANGE: y", True),
    ],
)
def test_pr_check(repo, messages, title, body, passes):
    base = commit(repo, "chore: base")
    for message in messages:
        head = commit(repo, message)
    event = {"pull_request": {"title": title, "body": body, "base": {"sha": base}, "head": {"sha": head}}}

    result = check(repo, "pull_request", event)

    assert result.returncode == (0 if passes else 1), result.stdout + result.stderr


@pytest.mark.parametrize(("extra", "returncode"), [("", 0), ("x", 1)])
def test_push_check_does_not_count_the_squash_merge_suffix(repo, extra, returncode):
    subject = "ci: " + "x" * 68 + extra
    head = {"id": "0" * 40, "message": f"{subject} (#123)\n\n* ci: x"}

    assert check(repo, "push", {"head_commit": head}).returncode == returncode


@pytest.fixture
def hooked_repo(repo):
    """A repo with the commit-msg hook enabled, as CONTRIBUTING.md sets it up."""
    (repo / ".githooks").mkdir()
    shutil.copy(ROOT / ".githooks" / "commit-msg", repo / ".githooks")
    (repo / ".github" / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / ".github" / "scripts")
    git(repo, "config", "core.hooksPath", ".githooks")
    return repo


def git_commit(repo, *args, **env):
    command = ["git", "commit", "-q", "--allow-empty", *args]
    return subprocess.run(command, cwd=repo, env=os.environ | env, capture_output=True, text=True)


@pytest.mark.parametrize(
    ("message", "accepted"),
    [
        ("feat(api)!: drop the old flag", True),
        ("fix: keep it\n\nBREAKING CHANGE: x", True),
        ("feat: Add it", False),
        ("feat: add it.", False),
        ("feat: " + "x" * 67, False),
        ("wip: add it", False),
    ],
)
def test_commit_msg_hook(hooked_repo, message, accepted):
    result = git_commit(hooked_repo, "-m", message)

    assert (result.returncode == 0) is accepted, result.stderr


def test_commit_msg_hook_ignores_the_editor_template(hooked_repo):
    # Subject typed on the first line of `git commit -v`: the comments and the diff follow with no blank line.
    (hooked_repo / "a.txt").write_text("a\n")
    git(hooked_repo, "add", "a.txt")
    editor = 'f() { sed "1s/.*/feat: add it/" "$1" >"$1.new" && mv "$1.new" "$1"; }; f'

    result = git_commit(hooked_repo, "-v", GIT_EDITOR=editor)

    assert result.returncode == 0, result.stderr
