# worktree

The `/git-wt` command for the [Oh My Pi](https://github.com/can1357/oh-my-pi) (`omp`) coding agent.
It asks for the missing arguments, runs `git-wt`, and shows the output. It uses no model request.

| Command | Runs |
| --- | --- |
| `/git-wt init [<url>... [<path>]]` | `git-wt init` |
| `/git-wt task [<TYPE> <NUM> <slug> [<repo>...]]` | `git-wt task` |
| `/git-wt review [<pr-url>]` or `/git-wt review [<repo> <branch>]` | `git-wt review` |

Without a job name, `/git-wt` asks for the job first. `task` and `review` accept `--root <root>`.
`init` asks for a missing URL list, then for the workspace path; a blank path means the default.
A cancelled question changes nothing, and so does a blank answer to any other question.

The command is not named `/worktree`: `omp` already uses that name for its built-in `/wt`.

## Requirements

`git-wt` must be on your `PATH`.

## Install

```bash
omp plugin marketplace add git@github.com:0x56696B/git-wt.git
omp plugin install worktree@git-wt
```

Restart open `omp` sessions to load the command.

## Develop

```bash
omp --no-extensions -e ./plugins/worktree/worktree.ts
```
