# Tasks: Workspace Command

**Input**: [spec.md](./spec.md), [plan.md](./plan.md)

## Phase 1: Python CLI (one owner: `src/`, `tests/`, `README.md`, `pyproject.toml`)

- [ ] T001 Shared helpers in `src/helpers/workspace.py`: `slugify`, `validate_slug`, `repo_name`, `is_git_url`, `run_git`, `is_bare_repo`, `default_branch`, `find_root`, `dash`.
- [ ] T002 `src/errors/clone_err.py` and `clone` returns the git error text; empty folder counts as absent.
- [ ] T003 Fix `add`: copied folder keeps its name; exclude match works and reads config when empty; copy error fails the command; local branch without worktree gives a named message.
- [ ] T004 `src/cmds/workspace/report.py` and `agents_md.py`: row report, two `AGENTS.md` templates, add-lines logic.
- [ ] T005 `git wt init` in `cmd_init.py`, `args.py`, wired in `main.py`.
- [ ] T006 `git wt task` in `cmd_task.py`, wired in `main.py`.
- [ ] T007 `pr_lookup.py` and `git wt review` in `cmd_review.py`, wired in `main.py`.
- [ ] T008 Tests: helpers, init (fresh, add, fail and rerun), task (all repos, subset, reuse, local branch, duplicate, existing AGENTS.md), review (repo and branch, duplicate, missing branch), add folder copy and exclude.
- [ ] T009 README command table and workflow; version bump to 1.1.0 in `pyproject.toml` and `main.py`.

## Phase 2: OMP plugin (same repo, `plugins/worktree/`, `.omp-plugin/`)

- [ ] T010 `plugins/worktree/package.json` and `worktree.ts` with `/git-wt`.
- [ ] T011 `.omp-plugin/marketplace.json` and `plugins/worktree/README.md` with install steps.
- [ ] T012 Typecheck the plugin with bun or tsc.

## Phase 3: Dotfiles (separate repo)

- [ ] T013 Role `git-wt` installing the CLI; verify command.
- [ ] T014 Delete `roles/agent-config/files/omp/agent/agents/worktree-setup.md`.

## Phase 4: Join check (parent)

- [ ] T015 Run pytest in `git-wt`, build a real temp workspace with the CLI, run init, task, review twice, and check a failed mid-run and a rerun.
- [ ] T016 Load the OMP plugin and check `/git-wt` appears.
