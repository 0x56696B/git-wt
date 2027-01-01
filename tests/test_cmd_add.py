import os
from pathlib import Path
from shutil import copy2

import pygit2 as pg
import pytest
from click.testing import CliRunner
from result import Err, Ok

from src.cmds.add.args_add import AddArgs
from src.cmds.add.cmd_add import add_worktree, copy_ignored_files
from src.cmds.clone.args_clone import CloneArgs
from src.cmds.clone.cmd_clone import clone_repository
from src.cmds.config.args_config import ConfigArgs
from src.cmds.config.cmd_config import configure
from src.errors.local_branch_exists_err import LocalBranchExistsErr
from src.errors.not_bare_repo_err import NotBareRepoErr
from src.exit_codes import ExitCode
from src.main import cli
from tests.git_helpers import git


def _make_bare_repo_with_main_worktree(tmp_path: Path) -> tuple[pg.Repository, Path]:
    bare = tmp_path / "bare"
    bare.mkdir()
    repo = pg.init_repository(str(bare), bare=True)

    sig = pg.Signature("Test", "test@test.com")
    tree_id = repo.TreeBuilder().write()
    repo.create_commit("refs/heads/main", sig, sig, "Initial commit", tree_id, [])
    repo.set_head("refs/heads/main")

    main_path = bare / "main"
    branch_ref: pg.Reference = repo.lookup_reference("refs/heads/main")
    repo.add_worktree("main", str(main_path), branch_ref)

    return repo, bare


class TestAddWorktreeNotBareRepo:
    def test_plain_directory_returns_err(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(str(tmp_path))

        args = AddArgs(
            new_branch_name="feat-x",
            derive_from_branch="main",
            should_nest_dirs=False,
            exclude=[],
            _force=False,
        )
        result = add_worktree(args)

        assert isinstance(result, Err)
        assert isinstance(result.err(), NotBareRepoErr)


class TestAddWorktreeUpToDate:
    def test_up_to_date_base_creates_worktree(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        repo, bare = _make_bare_repo_with_main_worktree(tmp_path)
        monkeypatch.chdir(str(bare))

        args = AddArgs(
            new_branch_name="feat-x",
            derive_from_branch="main",
            should_nest_dirs=False,
            exclude=[],
            _force=False,
        )
        result = add_worktree(args)

        assert isinstance(result, Ok)
        assert (bare / "feat-x").exists()


class TestAddWorktreeFastForward:
    def test_fast_forward_base_does_not_crash(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        repo, bare = _make_bare_repo_with_main_worktree(tmp_path)

        # Add a second commit to main so it is ahead of HEAD
        sig = pg.Signature("Test", "test@test.com")
        blob_id = repo.create_blob(b"content")
        tb = repo.TreeBuilder()
        tb.insert("file.txt", blob_id, pg.GIT_FILEMODE_BLOB)
        tree_b = tb.write()
        parent: pg.Commit = repo.lookup_reference("refs/heads/main").peel(pg.Commit)
        repo.create_commit("refs/heads/main", sig, sig, "second commit", tree_b, [parent.id])

        # Detach HEAD at the first commit so main is one ahead (FASTFORWARD scenario)
        # pygit2 1.19.2 has no set_head_detached; write the HEAD file directly
        with open(os.path.join(str(bare), "HEAD"), "w") as f:
            f.write(str(parent.id) + "\n")

        # Capture target OID (tip of main after second commit) before calling add_worktree
        target_oid: pg.Oid = repo.lookup_reference("refs/heads/main").peel(pg.Commit).id

        monkeypatch.chdir(str(bare))

        args = AddArgs(
            new_branch_name="feat-y",
            derive_from_branch="main",
            should_nest_dirs=False,
            exclude=[],
            _force=False,
        )
        result = add_worktree(args)

        # Must succeed — old code raised GitError from checkout_tree on bare repo
        assert isinstance(result, Ok)
        assert (bare / "feat-y").exists()
        # Non-crash check — set_target is a no-op until fetch is wired (see TODO in cmd_add.py FF block)
        assert repo.lookup_reference("refs/heads/main").peel(pg.Commit).id == target_oid


@pytest.fixture
def bare_with_ignored_files(tmp_path: Path, make_origin, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A cloned bare repo whose main worktree has ignored files and folders. The cwd is the bare repo."""
    bare = (tmp_path / "bare").resolve()
    assert isinstance(clone_repository(CloneArgs(repository_link=make_origin("app").url, dest=bare)), Ok)

    main = bare / "main"
    (main / "local.cfg").write_text("local\n")
    (main / "skip.cfg").write_text("skip\n")
    (main / "sub" / "nested.cfg").write_text("nested\n")
    (main / "cache" / "deep").mkdir(parents=True)
    (main / "cache" / "deep" / "data").write_text("data\n")
    (main / "certs").mkdir()  # git tracks no file in this folder
    (main / "certs" / "dev.cfg").write_text("dev\n")
    (main / "README.md").write_text("changed, not committed\n")
    monkeypatch.chdir(bare)

    return bare


class TestAddWorktreeCopy:
    def test_ignored_entries_keep_their_relative_path(self, bare_with_ignored_files: Path) -> None:
        result = add_worktree(AddArgs("feat-x", "main"))

        worktree = bare_with_ignored_files / "feat-x"
        assert isinstance(result, Ok)
        assert (worktree / "cache" / "deep" / "data").read_text() == "data\n"
        assert (worktree / "sub" / "nested.cfg").read_text() == "nested\n"
        assert not (worktree / "deep").exists()  # the folder content must not spill into the root
        assert not (worktree / "nested.cfg").exists()
        assert (worktree / "certs" / "dev.cfg").read_text() == "dev\n"
        assert (worktree / "README.md").read_text() == "# app\n"  # modified tracked files stay behind

    def test_exclude_option_matches_name_and_path(self, bare_with_ignored_files: Path) -> None:
        result = CliRunner().invoke(cli, ["add", "feat-x", "main", "--exclude=cache,certs,sub/nested.cfg", "-e", "skip.*"])

        worktree = bare_with_ignored_files / "feat-x"
        assert result.exit_code == ExitCode.SUCCESS, result.output
        assert (worktree / "local.cfg").is_file()
        assert not (worktree / "cache").exists()
        assert not (worktree / "certs").exists()
        assert not (worktree / "sub" / "nested.cfg").exists()
        assert not (worktree / "skip.cfg").exists()

    def test_configured_exclude_applies_without_the_option(self, bare_with_ignored_files: Path) -> None:
        configure(ConfigArgs(str(bare_with_ignored_files), (), (), ("cache/",), "", False))

        result = CliRunner().invoke(cli, ["add", "feat-x", "main"])

        worktree = bare_with_ignored_files / "feat-x"
        assert result.exit_code == ExitCode.SUCCESS, result.output
        assert (worktree / "skip.cfg").is_file()
        assert not (worktree / "cache").exists()

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
    def test_copy_error_fails_the_command(self, bare_with_ignored_files: Path) -> None:
        (bare_with_ignored_files / "main" / "local.cfg").chmod(0)

        result = CliRunner().invoke(cli, ["add", "feat-x", "main"])

        assert result.exit_code == ExitCode.ERR_WORKSPACE

    @pytest.mark.parametrize("name", ["local.cfg", "data"])  # a file entry, and a file inside a folder entry
    def test_rerun_completes_a_copy_that_failed_part_way(
        self, bare_with_ignored_files: Path, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        def disk_full(source, target):
            if Path(source).name != name:
                return copy2(source, target)
            Path(target).write_text("d")
            raise OSError(28, "No space left on device")

        with monkeypatch.context() as patch:
            patch.setattr("src.cmds.add.cmd_add.copy2", disk_full)
            assert isinstance(add_worktree(AddArgs("feat-x", "main")), Err)

        main, worktree = bare_with_ignored_files / "main", bare_with_ignored_files / "feat-x"
        assert isinstance(copy_ignored_files(main, worktree, []), Ok)
        assert (worktree / "local.cfg").read_text() == "local\n"
        assert (worktree / "cache" / "deep" / "data").read_text() == "data\n"
        assert not list(worktree.rglob(".git-wt-*"))

    def test_local_branch_without_worktree_is_named(self, bare_with_ignored_files: Path) -> None:
        git(bare_with_ignored_files, "branch", "feat-x", "main")

        result = add_worktree(AddArgs("feat-x", "main"))

        assert isinstance(result, Err)
        assert result.err_value == LocalBranchExistsErr("feat-x")
        assert not (bare_with_ignored_files / "feat-x").exists()
