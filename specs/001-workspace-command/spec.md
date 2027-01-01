# Feature Specification: Workspace Command

**Feature Branch**: `feat/workspace-init`

**Created**: 2026-12-30

**Status**: Draft

**Input**: Replace the `worktree-setup` agent with a deterministic command. The logic lives in `git-wt`. An OMP command calls it. No model takes part.

## Background

Today an OMP agent (`worktree-setup`) builds multi-repo workspaces with `git-wt`. A model runs the steps. The steps are fixed rules, so code can run them.

A workspace looks like this:

```
<root>/
  AGENTS.md
  repos/<repo>/            # bare clone
    <default>/             # default-branch worktree
    <branch-dashed>/       # one worktree per task branch
  main/<repo>  -> ../repos/<repo>/<default>
  <TYPE>-<NUM>-<slug>/     # task folder
    AGENTS.md
    <repo>     -> ../repos/<repo>/<branch-dashed>
```

All links are relative. `<branch-dashed>` is the branch name with each `/` replaced by `-`.

## Command Surface

| Job | Shell | OMP |
|---|---|---|
| New project, add repo | `git wt init <url>... [<path>]` | `/git-wt init` |
| New project (alias) | `git wt clone <url> [<path>]` | `/git-wt init` |
| New task | `git wt task <TYPE> <NUM> <slug> [<repo>...]` | `/git-wt task` |
| PR review by link | `git wt review <pr-url>` | `/git-wt review` |
| PR review by branch | `git wt review <repo> <branch>` | `/git-wt review` |

`init` and `clone` are one command: `clone` is an alias of `init` and does the same thing.

`init` arguments are repo URLs first. The last word is the workspace path when it is not a repo URL. With one URL and no path, the workspace root is `<cwd>/<repo>`. With two or more URLs and no path, the command refuses and shows the path syntax.

`task` and `review` find the workspace from the current folder or a parent folder. `--root <root>` overrides this.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Set up a project and add repos (Priority: P1)

The user gives one or more repo URLs and, if wanted, a root folder. The command builds the workspace. The same command later adds more repos. `git wt clone` is the same command.

**Why this priority**: Every other job needs a workspace.

**Independent Test**: Run `init` with two local repos and a path. Compare the folders, links and `AGENTS.md` with the layout above. Then run `init` with one URL and no path.

**Acceptance Scenarios**:

1. **Given** no root folder, **When** the user runs `init` with two URLs and a path, **Then** both repos exist in `repos/`, both have a link in `main/`, and the workspace `AGENTS.md` exists.
2. **Given** a workspace, **When** the user runs `init` with one new URL, **Then** only that repo is added.
3. **Given** the second of three URLs has no access, **When** the user runs `init`, **Then** the command stops at that repo, keeps the first, and names the repos not done.
4. **Given** that stopped run, **When** the user fixes access and runs the same line, **Then** only the missing repos are added and the first repo does not change.
5. **Given** the folder `~/projects` and the URL for `agent-workspace`, **When** the user runs `git wt init <url>` or `git wt clone <url>` with no path, **Then** the workspace root is `~/projects/agent-workspace`, and the repo is at `~/projects/agent-workspace/repos/agent-workspace`.
6. **Given** `git wt clone <url> <path>` and `git wt init <url> <path>`, **When** both start from the same state, **Then** they give the same result.
7. **Given** a folder outside any workspace, two URLs and no path, **When** the user runs `init`, **Then** the command refuses before any change and shows the path syntax.
8. **Given** the folder `~/projects/worktree-test` is a workspace, **When** the user runs `git wt init <url>` from inside it, **Then** the repo is added to `worktree-test/repos/<repo>` and no nested workspace is made.

### User Story 2 - Start a task (Priority: P1)

The user gives a type, ticket number and slug. The command makes a task folder with one worktree per repo, on a new branch from the newest default branch.

**Why this priority**: This is the daily job.

**Independent Test**: In a two-repo workspace, run `task STORY 123 add-login`. Check the folder, the links, the branch `feat-123-add-login` and the task `AGENTS.md`.

**Acceptance Scenarios**:

1. **Given** a workspace with repos `api`, `web`, `docs`, **When** the user names no repo, **Then** all three get a worktree and a link.
2. **Given** the same workspace, **When** the user names `api web`, **Then** only those two get a worktree and a link.
3. **Given** an existing task for `api`, **When** the user runs the same task with `web`, **Then** `web` is added and the existing lines in `AGENTS.md` stay.
4. **Given** the branch already exists on origin, **When** the user runs the task, **Then** the worktree uses that branch.
5. **Given** a task folder for ticket 123 with another slug, **When** the user runs a task for ticket 123, **Then** the command refuses and names the existing folder.

### User Story 3 - Review a pull request (Priority: P2)

The user gives a PR link, or a repo and branch. The command makes a review folder with one worktree of the source branch.

**Why this priority**: Less frequent than a task.

**Independent Test**: Run `review <repo> <branch>` against a local repo with a pushed branch. Check the folder, the link and the read-only line.

**Acceptance Scenarios**:

1. **Given** a GitHub or Azure DevOps PR link for a repo in the workspace, **When** the user runs `review`, **Then** the folder `PR-REVIEW-<number>-<slug>` holds a link to the source branch.
2. **Given** a repo and a branch on origin, **When** the user runs `review`, **Then** the same kind of folder exists without a login to the PR host.
3. **Given** an existing review folder, **When** the user runs the same line, **Then** the worktree moves forward only and nothing else changes.
4. **Given** a PR link from a fork, **When** the user runs `review`, **Then** the command refuses and says that forks are not supported.

### User Story 4 - Use it inside OMP (Priority: P2)

The user types `/git-wt` with all, some or none of the details. The command asks for each missing detail and then runs the matching `git wt` command.

**Why this priority**: The user wants no list of arguments to remember.

**Independent Test**: Type `/git-wt task` with no details. Answer the questions. Check that no model request happens and the result equals the shell command.

**Acceptance Scenarios**:

1. **Given** a full line, **When** the user runs it, **Then** no question appears.
2. **Given** no arguments, **When** the user runs `/git-wt`, **Then** the first question offers the four jobs.
3. **Given** a partial line, **When** the user runs it, **Then** the command asks only for the missing details.
4. **Given** the user cancels a question, **When** the command ends, **Then** nothing changed.
5. **Given** `git-wt` is not installed, **When** the user runs `/git-wt`, **Then** the message says so and nothing changes.

### Edge Cases

- A second URL or a new URL has the same repo name as another repo with a different address: stop, change nothing for that repo.
- `repos/<repo>` is a non-empty folder but not a bare repo: stop. Never remove it. An empty folder is a failed clone, so clone into it.
- `repos/<repo>` is a bare repo without its default worktree or `main/` link (an interrupted run): add only the missing parts.
- A link path holds a real file or folder: stop. Never replace it.
- A local branch exists without a worktree: stop and name the branch.
- The default worktree cannot move forward to origin: stop and show the git error.
- A named repo is not in the workspace: refuse before any change.
- The root has no `repos/` and `main/` (another layout): `task` and `review` refuse.
- An empty slug, a slug with `/` or spaces, or an unknown type: refuse before any change.

## Requirements *(mandatory)*

### Functional Requirements

**Common**

- **FR-001**: The same input and the same remote state MUST give the same result. No model takes part.
- **FR-002**: The system MUST NOT delete, reset, force or overwrite anything that exists. It MAY add lines to a task `AGENTS.md` and move a clean branch forward.
- **FR-003**: On the first failed repo the system MUST stop, keep finished work, exit non-zero, and list done, failed and not started repos.
- **FR-004**: A second run of the same line MUST add only what is missing and leave finished work unchanged.
- **FR-005**: The system MUST check all names and arguments before the first change.
- **FR-006**: The system MUST verify each link and branch before it reports success.
- **FR-007**: The system MUST NOT read or print the content of `.env` files.

**Init**

- **FR-008**: The repo name is the last part of the URL without `.git`.
- **FR-009**: `init` MUST accept a missing root, an empty root, or an existing workspace. It MUST refuse any other non-empty folder.
- **FR-010**: `init` MUST create the workspace `AGENTS.md` only when it does not exist.
- **FR-025**: A failed clone MUST report the git error. An empty `repos/<repo>` folder counts as absent, so the same line can run again.
- **FR-035**: `git wt clone <url> [<path>]` MUST be an alias of `git wt init <url>... [<path>]` and give the same result. The old bare-only `clone` behavior is removed.
- **FR-036**: Arguments are repo URLs first. The last word is the path when it is not a repo URL. With one URL and no path, the workspace root is `<cwd>/<repo>`, unless the current folder is inside an existing workspace.
- **FR-040**: With no path, when the current folder or a parent folder has `repos/` and `main/` (the FR-027 walk-up), every URL MUST be added to that nearest workspace, not to a new nested workspace.
- **FR-037**: Outside a workspace, with two or more URLs and no path, the command MUST refuse before any change and show the path syntax.
- **FR-038**: Every repo MUST sit in `<root>/repos/<repo>`, never directly in `<root>` or in the current folder. With a default path, `<cwd>/<repo>` is the root and holds `repos/<repo>`, `main/` and `AGENTS.md`.
- **FR-039**: An explicit path MUST work as the workspace root, as before.

**Task**

- **FR-011**: Types are `BUG`, `STORY`, `ISSUE`, `POC`, `RESEARCH`, `CHORE`, accepted in any case. A task without a ticket uses `00000`.
- **FR-012**: The branch is `<prefix>-<NUM>-<slug>`, or `<prefix>-<slug>` for `00000`. Prefixes: `BUG` `fix`, `STORY` and `ISSUE` `feat`, `POC` `poc`, `RESEARCH` `research`, `CHORE` `chore`.
- **FR-013**: Without repo names the task covers every repo in the workspace, in name order. A broken entry in `repos/` refuses the task before any change.
- **FR-014**: A new branch MUST start from the default branch. The task job moves the default worktree forward to origin first, then runs `git wt add <branch> <default>`. `add` alone does not fetch.
- **FR-015**: Ignored files of the default worktree (for example `.env`) MUST be present in a new worktree.
- **FR-026**: A failed copy MUST fail that repo. Verification (FR-006) MUST include the copied files.
- **FR-027**: `task` and `review` MUST use the nearest folder, from the current one upward, that has both `repos/` and `main/`. Without one they refuse.
- **FR-016**: Ignored folders (for example `node_modules/`) MUST NOT spill their content into the worktree root.

**Review**

- **FR-017**: A PR link MUST give the repo, PR number, source branch and title. The slug comes from the title.
- **FR-018**: Without a PR link the folder is `PR-REVIEW-00000-<slug>`, and the slug comes from the branch.
- **FR-029**: A derived slug is lower case. Each run of other characters than `a-z` and `0-9` becomes one `-`. Leading and trailing `-` are removed. A typed slug MUST already have this form.
- **FR-030**: The fork refusal applies to PR links only. By repo and branch, a missing branch gives "branch not on origin".
- **FR-019**: The review `AGENTS.md` MUST say that the review is read-only.

**OMP command**

- **FR-020**: The OMP command ships from the `git-wt` repo as an OMP plugin.
- **FR-021**: It MUST ask only for missing details and MUST run no model request.
- **FR-022**: It MUST hold no workspace logic of its own.
- **FR-031**: Without a job name it MUST ask for the job first.

**Preflight and report**

- **FR-032**: Before any change the system MUST check that `git-wt` runs, resolve the root to its real path, and run `add` and `pull` from `repos/<repo>`.
- **FR-033**: Each run MUST report one line per repo: action (`created`, `pulled`, `reused`, `failed`, `not started`), worktree path, branch, HEAD, and the reason for a failure.
- **FR-034**: A task folder MUST be a real folder, never a link.

**Removal**

- **FR-023**: After all four jobs work, the `worktree-setup` agent MUST be removed from dotfiles.

### Key Entities

- **Workspace**: root folder with `repos/`, `main/` and `AGENTS.md`.
- **Repo**: one bare clone with its default worktree.
- **Task folder**: type, number, slug, branch and linked repos.
- **Review folder**: PR number, slug, one repo and its source branch.

## Success Criteria *(mandatory)*

- **SC-001**: Each of the four jobs takes one line in the shell.
- **SC-002**: No job uses a model request.
- **SC-003**: A second run of any finished line changes no file, link or branch, except a forward move of a review branch.
- **SC-004**: After any failed run, the same line finishes the job with no manual cleanup, when the cause is fixed.

## Assumptions

- Clone and fetch use SSH keys from the SSH agent, as `git-wt` does today. HTTPS logins are out of scope.
- A PR link needs a signed-in host tool (`gh` for GitHub, `az` for Azure DevOps).
- The shell commands never ask questions. They fail with a usage message.
- Fork PRs are out of scope.
- `git-wt` is installed and on `PATH`. The dotfiles `git-wt` role installs it with Homebrew (see `specs/002-install/spec.md`).
- Changes to the existing commands are limited to: a failed `clone` returns the real git error (FR-025), a failed file copy in `add` is an error (FR-026), the `add` ignored-folder and exclude fix (FR-016), and the `clone` alias (FR-035).

## Resolved Questions

- **Q1 (FR-016)**: Fixed. `git wt add` keeps the folder name, and both exclude paths work.
- **Q2 (FR-018)**: Use `00000` for a review by repo and branch.
- **Q3**: The dotfiles `git-wt` role installs the CLI with Homebrew (see `specs/002-install/spec.md`).
