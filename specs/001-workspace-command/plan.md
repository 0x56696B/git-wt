# Implementation Plan: Workspace Command

**Branch**: `feat/workspace-init` | **Date**: 2026-12-30 | **Spec**: [spec.md](./spec.md)

## Summary

Add three commands to `git-wt`: `init`, `task`, `review`. Each builds one part of the workspace layout with plain Python and git calls. The same repo ships an OMP plugin with one `/git-wt` command that asks for missing arguments and runs `git-wt`. Two small fixes in `clone` and `add` make the layout correct.

## Technical Context

- Python 3.12+, click for the CLI, pygit2 for clones and worktrees, `subprocess` for plain git.
- Tests: pytest. A test builds throwaway git repos with `git init` and a local bare `origin`.
- OMP plugin: TypeScript, `pi.registerCommand`, `pi.exec`, `ctx.ui.input` and `ctx.ui.select`.
- Dotfiles: one role installs `git-wt`. The `worktree-setup` agent file is deleted.

## Project Structure

```
src/
  main.py                      # register init, task, review
  helpers/workspace.py         # slug, repo name, git runner, root discovery, layout check
  errors/workspace_err.py      # WorkspaceErr(code, message)
  errors/clone_err.py          # CloneErr(message)
  errors/copy_err.py           # CopyErr
  cmds/workspace/
    args.py                    # InitArgs, TaskArgs, ReviewArgs
    cmd_init.py                # run_init
    cmd_task.py                # run_task
    cmd_review.py              # run_review
    report.py                  # RepoRow, Report, format and print
    agents_md.py               # the two templates and the add-lines logic
    pr_lookup.py               # PR link -> repo, number, source branch, title
  cmds/clone/cmd_clone.py      # return CloneErr(message) with the git text
  cmds/add/cmd_add.py          # folder keeps its name; exclude works; copy error -> CopyErr
plugins/worktree/
  package.json                 # omp.extensions: ["./worktree.ts"]
  worktree.ts                  # the /worktree command
.omp-plugin/marketplace.json   # lists the worktree plugin
tests/
  test_workspace_init.py
  test_workspace_task.py
  test_workspace_review.py
  test_workspace_helpers.py
```

## Command Contract

### `git wt init <url>... [<path>]` and alias `git wt clone <url> [<path>]`

Arguments are URLs first. The last word is the path when it is not a repo URL. Without a path: inside a workspace (walk-up for `repos/` and `main/`) the root is that workspace; outside one, a single URL gives root `<cwd>/<repo>`; two or more URLs refuse with the path syntax. `clone` runs the same command. Repos always go to `<root>/repos/<repo>`.

1. Check the URLs and repo names first. Repo name is the last URL part without `.git`. Two URLs with one name: refuse.
2. Root must be missing, empty, or an existing workspace (`repos/` and `main/`). Else refuse.
3. `mkdir -p <root>/repos <root>/main`.
4. For each URL:
   - Repo absent (or `repos/<repo>` is an empty folder): clone into it with the existing clone path. On failure: row `failed` with the git error, stop.
   - Repo present as a bare repo: its `origin` URL must equal the URL, else fail. Add only the missing parts: default worktree, `main/<repo>` link.
   - Make `main/<repo>` -> `../repos/<repo>/<default>`.
5. Write `<root>/AGENTS.md` when missing.
6. Verify links and branches. Print rows. Any failure: exit 1 and name done, failed and not started repos.

### `git wt task <TYPE> <NUM> <slug> [<repo>...] [--root <root>]`

1. Check all inputs first: type (six names, any case), number (digits or `00000`), slug (`a-z0-9` joined by single `-`), root, repo names. No repo names: every bare repo in `repos/`, in name order. A broken `repos/` entry refuses.
2. Duplicate guard: when `NUM != 00000`, `<root>/<TYPE>-<NUM>-*` with another name refuses.
3. Branch: `<prefix>-<NUM>-<slug>` (or `<prefix>-<slug>` for `00000`).
4. `mkdir -p <root>/<TYPE>-<NUM>-<slug>`.
5. For each repo, in order, stop at the first failure (mark later repos `not started`):
   - Worktree folder exists: `reused`.
   - Branch on origin: `git wt pull` path: `pulled`.
   - Local branch, no worktree: fail.
   - Move the default worktree forward: `git -C <default worktree> pull --ff-only origin <default>`. Failure: fail with the git error.
   - Run `add_worktree` from the bare repo folder. Failure: fail.
   - Link `<root>/<F>/<repo>` -> `../repos/<repo>/<D>`. A real file or folder there: fail.
6. Write or extend the task `AGENTS.md`.
7. Verify each linked repo: `readlink`, `branch --show-current`, `log -1 --format='%h %s'`. Print rows.

### `git wt review <pr-url> [--root <root>]` or `git wt review <repo> <branch> [--root <root>]`

1. PR link: `gh pr view <url> --json headRefName,title,isCrossRepository` for GitHub. `isCrossRepository` true: refuse as a fork. Azure DevOps link: `az repos pr show` (best effort; a failure gives the tool's error). Tool missing or not signed in: fail with the tool's error.
2. Repo and branch: number `00000`, slug from the branch.
3. Folder `PR-REVIEW-<number>-<slug>`. Duplicate guard when number is not `00000`.
4. Repo must be a bare repo in the workspace.
5. Worktree folder exists: `git -C <folder> pull --ff-only origin <branch>`, row `reused`. Else `pull_worktree`, row `pulled`. Missing on origin: fail with "source branch not on origin".
6. One link. `AGENTS.md` with the read-only line. Verify and print rows.

### Fixes in `add`

- A copied ignored folder keeps its name: `copytree(src, worktree_path / src.name)`.
- `--exclude` works: match on the entry name and on the path relative to the default worktree. When the list is empty, read `copy_exclude` from the repo config.
- A copy error returns `Err(CopyErr())` and the CLI exits with `ERR_WORKSPACE`.
- A local branch that exists without a worktree gives a message naming the branch.

### Fixes in `clone`

- `pg.GitError` returns `Err(CloneErr(str(e)))`. The CLI prints the git text and exits non-zero.
- An empty destination folder counts as absent.

## OMP Plugin

OMP 19.4.5 has a built-in `/wt` with alias `worktree`. The plugin command is `/git-wt` so it does not shadow that alias.

- `/git-wt [init|task|review] [args...]`.
- Checks `git-wt --version` first.
- Asks only for missing parts (select for the job and type, input for root, URLs, number, slug, branch, link). A dismissed dialog cancels with no change.
- Runs `git-wt <job> ...` with `pi.exec`, cwd `ctx.cwd`, and shows all output.
- No workspace logic in the plugin.

## Dotfiles

- New role `git-wt`: installs with `uv tool install "git+ssh://git@github.com/0x56696B/git-wt.git@v1.0.3"` or the existing pattern in `development-tools`. Verify with `git-wt --version`.
- Delete `roles/agent-config/files/omp/agent/agents/worktree-setup.md`.

## Out of Scope

- Repo config entries make the workspace depend on `~/.gitconfig_wt`. Not required.
- Pushing, opening PRs, or changing an existing default branch other than a fast-forward.
