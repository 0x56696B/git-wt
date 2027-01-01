from pathlib import Path

import pytest

from src.helpers.workspace import find_root, is_git_url, normalize_url, repo_name, slugify, validate_slug


@pytest.mark.parametrize(
    "text, slug",
    [
        ("Fix: Payment/timeout (again)!", "fix-payment-timeout-again"),
        ("feat/add_login", "feat-add-login"),
        ("  ---  ", ""),
    ],
)
def test_derived_slug(text: str, slug: str) -> None:
    assert slugify(text) == slug


@pytest.mark.parametrize("slug", ["Add-login", "add--login", "-add", "add/login", "add login", ""])
def test_typed_slug_must_already_be_normalized(slug: str) -> None:
    assert not validate_slug(slug)


@pytest.mark.parametrize(
    "url, name",
    [
        ("git@github.com:runkora/kora.git", "kora"),
        ("git@host:kora", "kora"),
        ("ssh://git@host:22/org/kora.git/", "kora"),
        ("https://dev.azure.com/org/project/_git/kora", "kora"),
        ("/srv/git/kora.git", "kora"),
        ("/srv/git/kora/.git", ""),
    ],
)
def test_repo_name_is_the_last_url_part(url: str, name: str) -> None:
    assert repo_name(url) == name


def test_urls_and_local_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "local").mkdir()

    assert is_git_url("git@github.com:a/b.git")
    assert is_git_url("https://github.com/a/b")
    assert is_git_url("local")
    assert not is_git_url("kora")
    assert not is_git_url("--upload-pack=x")
    # a relative path would be resolved from the bare repo by a later fetch
    assert normalize_url("local") == str(tmp_path.resolve() / "local")
    assert normalize_url("git@github.com:a/b.git") == "git@github.com:a/b.git"


def test_root_is_the_nearest_folder_with_repos_and_main(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    worktree = root / "repos" / "api" / "feat-x"
    worktree.mkdir(parents=True)
    (root / "main").mkdir()
    (worktree / "main").mkdir()  # only one of the two folders
    task = root / "STORY-1-x"
    task.mkdir()
    (task / "api").symlink_to("../repos/api/feat-x")

    assert find_root(task / "api") == root.resolve()
    assert find_root(root) == root.resolve()
    assert find_root(tmp_path) is None
