# Research: Half-Made Worktree

## Observed on 2027-01-01 with git-wt 1.1.0

- Write error during checkout (`ulimit -f`): the run exits 180. The folder stays. The next run prints `reused` and exits 0. One file is missing and one file is cut short.
- `kill -9` during checkout (4 points): the next run prints `reused` and exits 0. Files are missing.
- In both cases `<bare>/worktrees/<name>/` holds `HEAD`, `commondir`, `gitdir`, and no `index`. A finished worktree has an `index`.

## Implementation notes

- Half-made: a registered worktree with no `index` in `<bare>/worktrees/<name>/`.
- Missing: a registered worktree whose folder does not exist. Its `index` can still exist.
- Locked: `<bare>/worktrees/<name>/locked` exists. Git's lock stops only `git worktree remove` and `prune`, so the tool checks the file itself.
- Guard for FR-009: an operating-system lock (`flock`) on the bare repo folder. It writes no file and ends with the process. One process must take it once, because a second `flock` on a new descriptor conflicts with the first. Not tested yet.
- `add` and `pull` catch only `OSError` from `add_worktree`. `pygit2.GitError` must be caught too.
- `repaired` needs a new `Status` value that also counts as done, or `AGENTS.md` is not written.
- `review` runs `git pull --ff-only` in the worktree, so the repair check must come first.
- `tests/test_workspace_task.py` expects that a copy failure keeps the worktree. FR-005 changes that.
- Open PR #23 also changes `src/cmds/add/cmd_add.py`.
