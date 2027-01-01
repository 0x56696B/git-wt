# git-wt: Git worktree manager for multi-repo workspaces and AI coding agents

[![CI](https://github.com/0x56696B/git-wt/actions/workflows/ci.yaml/badge.svg)](https://github.com/0x56696B/git-wt/actions/workflows/ci.yaml)
[![Release](https://img.shields.io/github/v/release/0x56696B/git-wt)](https://github.com/0x56696B/git-wt/releases)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
[![License: GPL-3.0](https://img.shields.io/github/license/0x56696B/git-wt)](LICENSE)

`git-wt` is a command-line tool that adds the `git wt` command to Git. It clones repositories as bare repos, gives each branch its own directory ([git worktree](https://git-scm.com/docs/git-worktree)), and copies ignored files such as `.env` into new worktrees. One command starts a task branch across many repositories, or checks out a GitHub or Azure DevOps pull request for review.

Use it to:

- work on several branches at the same time without `git stash`
- run several AI coding agents in parallel, one worktree per agent
- keep `.env` files and `node_modules` when you create a worktree
- change many repositories under one task folder

## Contents

- [Install](#install)
- [Quick start](#quick-start)
- [Multi-repo workspaces, tasks and PR review](#multi-repo-workspaces-tasks-and-pr-review)
- [Commands](#commands)
- [Instructions for AI agents](#instructions-for-ai-agents)
- [How is git-wt different from git worktree?](#how-is-git-wt-different-from-git-worktree)
- [Configuration](#configuration)

## Install

On macOS, install with [Homebrew](https://brew.sh):

```bash
brew install 0x56696B/tap/git-wt
git-wt --version
```

`brew upgrade git-wt` installs a newer release.

On other systems, install from GitHub with `pipx` or `uv`:

```bash
pipx install --python python3.13 git+https://github.com/0x56696B/git-wt.git
# or
uv tool install --python 3.13 git+https://github.com/0x56696B/git-wt.git

git-wt --version
```

Git finds the `git-wt` executable on your `PATH`, so `git wt <command>` and `git-wt <command>` are the same.

Requirements:

- for `pipx` or `uv`, Python 3.12, 3.13 or 3.14 (the pinned `pygit2` has no prebuilt package for 3.15); Homebrew installs its own Python
- `git` on `PATH`
- for SSH URLs, an SSH agent with your key loaded (`ssh-add`)
- for pull request links, a signed-in `gh` (GitHub) or `az` with the `azure-devops` extension (Azure DevOps)

## Quick start

```bash
cd ~/projects
git wt clone git@github.com:acme/my-app.git   # bare repo in my-app/repos/my-app
cd my-app/main/my-app                         # default branch worktree

git wt add feat/auth main      # new branch from main, in repos/my-app/feat-auth
git wt pull feat/payments      # worktree for a branch that is on origin
git wt list -v                 # all worktrees and their paths
git wt rm feat-auth            # remove a worktree; the branch stays
```

A `/` in a branch name becomes `-` in the directory name and in the local branch name that `add` creates. `add` copies git-ignored files from the base worktree into the new one.

## Multi-repo workspaces, tasks and PR review

```bash
# Several repos need a workspace path, given last
git wt init git@github.com:acme/api.git git@github.com:acme/web.git ~/projects/acme
cd ~/projects/acme

git wt init git@github.com:acme/docs.git   # add one more repo

git wt task STORY 123 add-login            # every repo, branch feat-123-add-login
git wt task BUG 00000 fix-typo web         # no ticket, one repo

git wt review https://github.com/acme/api/pull/42
git wt review web feat/payment             # repo and branch
```

The layout:

```text
acme/
├── AGENTS.md                  # workspace guide for AI agents
├── repos/api/                 # bare repo
│   ├── main/                  # one directory per branch
│   └── feat-123-add-login/
├── main/api -> ../repos/api/main
├── STORY-123-add-login/       # task folder: AGENTS.md and one link per repo
└── PR-REVIEW-42-<slug>/       # review folder, read-only by convention
```

- `init` and `clone` are the same command. The last argument is the workspace path when it is not a repository URL (`scheme://…` or `host:path`). Use a `file://` URL for a local repository.
- Without a path, repos go into the workspace around the current directory. Outside a workspace, one URL creates `./<repo>`, and several URLs are refused.
- `task` types are `BUG`, `STORY`, `ISSUE`, `POC`, `RESEARCH` and `CHORE`. Use `00000` when there is no ticket number. The branch starts from the newest default branch.
- `task` and `review` find the workspace from the current directory upward. `--root <root>` overrides this.
- `init`, `task` and `review` stop at the first repo that fails and never delete, reset or overwrite your files in a finished worktree. Run the same line again to add what is missing.
- A worktree whose checkout never finished, or whose folder is gone, is removed and made again. Edits in that folder are lost. This applies to `init`, `task`, `review`, `add` and `pull`. A worktree locked with `git worktree lock` is left alone, and the command fails.
- A failed checkout or file copy removes the new worktree. While one run makes a worktree in a repo, a second run for that repo stops.

In the [Oh My Pi](https://github.com/can1357/oh-my-pi) coding agent, the [`/git-wt` plugin](plugins/worktree/README.md) runs `init`, `task` and `review` and asks for missing arguments.

## Commands

| Command | What it does | Run it from |
|---------|--------------|-------------|
| `git wt init <url>... [<path>]` | Set up a workspace, or add repos to it. Alias: `clone`. | anywhere |
| `git wt task <TYPE> <NUM> <slug> [<repo>...]` | Create a task folder with one worktree per repo. | inside a workspace |
| `git wt review <pr-url>` or `<repo> <branch>` | Create a review folder for a pull request. | inside a workspace |
| `git wt add <branch> <base>` | Create a worktree on a new branch. | inside a repo |
| `git wt pull <branch>` | Fetch a branch from origin into a new worktree. | inside a repo |
| `git wt list [-v]` | List worktrees. Marks `[unmerged]` and `[prunable]`. | inside a repo |
| `git wt rm <worktree>... [--force]` | Remove worktrees. | inside a repo |
| `git wt destroy <repo-dir> [--force]` | Delete one bare repo and all its worktrees. | anywhere |
| `git wt config [options]` | View or change the settings of a repo. | inside a repo |

"Inside a repo" means the bare repo `repos/<repo>` or one of its worktrees.

For help, run `git-wt <command> --help`. `git wt --help` does not work, because Git looks for a manual page.

## Instructions for AI agents

These rules apply when you, an AI coding agent, use `git-wt` for a user.

**Before the first command**

1. Run `git-wt --version`. If it fails, tell the user to install `git-wt`. Do not use `git worktree add` in its place inside a workspace.
2. Read `AGENTS.md` in the workspace root or task folder, if there is one.

**Which command to use**

| User wants | Run |
|------------|-----|
| Set up a project or add a repo | `git-wt init <url>... [<path>]` |
| Start work on a ticket | `git-wt task <TYPE> <NUM> <slug> [<repo>...]` |
| Review a pull request | `git-wt review <pr-url>` |
| New branch in one repo | `git-wt add <branch> <base>` |
| Check out a colleague's branch | `git-wt pull <branch>` |

**Rules**

- Always give `add` a base, usually `main`. Without a base, `add` crashes. The base must have a worktree.
- `add` does not fetch. It starts from the local base branch. `task` starts from the newest default branch.
- `rm` deletes uncommitted and untracked files without a warning. Run `git status` in the worktree first. `rm` only checks for unmerged commits.
- `rm` keeps the local branch. `add` then refuses that branch name.
- Never use `rm --force` or `destroy` unless the user asks for it. `destroy` asks for confirmation, and deletes all branches and uncommitted work.
- Do not commit in a `PR-REVIEW-*` folder.
- All commands are non-interactive except `destroy`.

**Output and exit codes**

`init`, `task` and `review` print one line per repo: status, repo, worktree path, branch, HEAD, then the subject or the failure reason. The status is `created`, `pulled`, `reused`, `repaired`, `failed` or `not started`. `add` and `pull` print `repaired` when they replaced a half-made worktree. There is no JSON output.

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | General error |
| 2 | Bad arguments |
| 168 | Not inside a bare repo or its worktrees |
| 169 | The worktree could not be created or removed |
| 170 | The base branch does not exist |
| 171 | The base branch cannot fast-forward |
| 172, 173, 174 | Config file cannot be read, written or accessed |
| 175 | `rm` refused: the branch has unmerged commits |
| 176 | Worktree not found |
| 177 | Directory not found |
| 178 | Branch not found on origin |
| 179 | Fetch failed |
| 180 | A repo failed in `init`, `task` or `review`, or a file copy failed |
| 181 | Workspace command refused before any change |

## How is git-wt different from git worktree?

| Task | `git worktree` | `git wt` |
|------|----------------|----------|
| Set up a bare repo with a default worktree | several manual steps | `git wt clone <url>` |
| Ignored files (`.env`, `node_modules`) in a new worktree | copy them yourself | copied by `add` and `task` |
| Remove a worktree with uncommitted files | refused without `--force` | deleted without a warning |
| Remove a worktree with unmerged commits | removed | refused without `--force` |
| One task across several repos | script it yourself | `git wt task` |
| Check out a pull request for review | find the branch, then add it | `git wt review <pr-url>` |

## Configuration

`git wt config` stores settings per repository in `~/.gitconfig_wt`. Run it inside the repo.

```bash
git wt config -e node_modules -e dist -e .turbo   # do not copy these into new worktrees
git wt config --default-branch develop            # branch for the unmerged check (default: main)
git wt config --list
```

`--add-command` and `--remove-command` save hook commands, but `git-wt` does not run them yet.

## License

GPL-3.0. See [LICENSE](LICENSE).
