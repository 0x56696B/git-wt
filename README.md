# git-wt

![License](https://img.shields.io/github/license/0x56696B/git-wt) ![Language](https://img.shields.io/github/languages/top/0x56696B/git-wt)

**git-wt** makes Git worktrees a first-class part of your workflow. Clone repos the right way, spin up isolated working environments per branch in seconds, and tear them down just as fast — without remembering a single plumbing command.

---

## Why worktrees?

The standard Git workflow — stash, switch branch, work, switch back, pop stash — gets painful fast. Worktrees let you check out multiple branches simultaneously, each in its own directory. No stashing. No context switching. Work on a hotfix in one terminal window while your feature branch stays untouched in another.

---

## Features

**Workspace setup.** `git wt init` (or `git wt clone`) builds a workspace: each repo is a bare clone in `repos/`, its default branch is linked in `main/`. No manual `git clone --bare` and no fiddling with `origin` HEAD refs.

**Ignored-file propagation.** When you create a new worktree, `git-wt` copies git-ignored files from the source branch — `.env`, `node_modules`, compiled outputs — so the new branch is immediately runnable. Control which patterns to skip via `--exclude` or the config file.

**Unmerged-commit protection.** `git wt rm` checks whether the branch has commits that haven't landed in the default branch yet. It won't delete anything until you confirm or pass `--force`.

**Per-repo lifecycle hooks.** Configure commands that run automatically after every `add` or `rm`:

```bash
git wt config --add-command "npm install" --add-command "cp .env.example .env"
git wt config --remove-command "docker compose down"
```

**Branch name sanitisation.** Branches like `feat/my-feature` are stored as `feat-my-feature` on disk, avoiding unintended subdirectory nesting.

---

## Command reference

| Command | Description |
|---------|-------------|
| `git wt init <url>... [<path>]` or `git wt clone <url>... [<path>]` | Set up a workspace (bare repos and `main/` links), or add repos to it. |
| `git wt add <branch> [from]` | Create a new worktree, optionally derived from a specific branch. |
| `git wt pull <branch>` | Fetch a remote branch and create a worktree for it. |
| `git wt rm <branch...>` | Remove one or more worktrees. Guards against unmerged work. |
| `git wt destroy <dir>` | Delete an entire bare repo and all its worktrees. |
| `git wt config [options]` | View or update per-repository settings. |
| `git wt task <TYPE> <NUM> <slug> [<repo>...]` | Create a task folder with one worktree per repo, on a new branch from the newest default branch. |
| `git wt review <pr-url>` or `git wt review <repo> <branch>` | Create a read-only review folder for a pull request. |

Run `git wt <command> --help` for the full options of any command.

---

## Workflow

```bash
# A workspace in ./my-app, the bare repo in my-app/repos/my-app
cd ~/projects
git wt clone git@github.com:acme/my-app.git
cd my-app/main/my-app

# New feature? Spin up a worktree — .env and node_modules already copied over
git wt add feat/auth main

# A colleague pushed a branch? Pull it as a worktree
git wt pull feat/payment-service

# Done with a branch? Remove it (merge check included)
git wt rm feat-auth
git wt rm feat-auth --force    # skip the merge check
git wt rm feat-a feat-b feat-c # remove several at once

# Done with a repo? Delete its bare repo and all its worktrees
git wt destroy ~/projects/my-app/repos/my-app
```

### Multi-repo workspace

```bash
# Several repos need the workspace path, given last
git wt init git@github.com:acme/api.git git@github.com:acme/web.git ~/projects/acme
cd ~/projects/acme

# Inside a workspace, more repos go into it
git wt init git@github.com:acme/docs.git

# STORY-123-add-login/ with links to one worktree per repo on branch feat-123-add-login
git wt task STORY 123 add-login        # every repo
git wt task BUG 00000 fix-typo web     # no ticket, one repo

# PR-REVIEW-<number>-<slug>/, from a GitHub or Azure DevOps link, or from a branch
git wt review https://github.com/acme/api/pull/42
git wt review web feat/payment
```

`init` and `clone` are one command. The last word is the workspace path when it is not a repo URL (`scheme://…` or `host:path`); a local repo path given last, after other words, is read as the path, so use a `file://` URL there. Without a path, the repos go into the workspace around the current folder. Outside a workspace, one URL creates `./<repo>` and several URLs are refused.

`task` and `review` find the workspace from the current folder upward; `--root <root>` overrides this. Each command prints one line per repo, stops at the first failed repo, and never deletes, resets or overwrites your files. Run the same line again to add what is missing.

---

## Per-repo configuration

`git wt config` stores settings per repository in `~/.gitconfig_wt`. Set once, applied every time:

```bash
# Skip these when copying ignored files to a new worktree
git wt config -e "node_modules" -e "dist" -e ".turbo"

# Set the default branch for merge checks
git wt config --default-branch develop

# View current settings for this repo
git wt config --list
```

---

## Requirements

- Python ≥ 3.12
- An SSH agent with your key loaded (`ssh-add`) for cloning and fetching
- `git` on `PATH` for `init`, `clone`, `task` and `review`
- For PR links: `gh` (GitHub) or `az` with the `azure-devops` extension (Azure DevOps), signed in

---

## Installation

```bash
pipx install https://github.com/0x56696B/git-wt/archive/refs/tags/v1.0.1.tar.gz
```

Once installed, Git picks it up automatically:

```bash
git wt --help
```

---

## License

GPL-3.0 — see `LICENSE`.
