# Contributing to git-wt

Read this file before you send a change. The full rules are in `specs/003-contribution-flow/spec.md`.

## Set up

1. Clone the repo.
2. Enable the hooks: `git config core.hooksPath .githooks`.
3. Install the dev dependencies: `pip install -e ".[dev]"`.

## Branch and pull request

- Make one branch for each change. Name it with the commit type, for example `feat/add-list-command` or `fix/rm-unmerged`.
- Open a PR to `main`.
- Merge PRs with squash and merge. The PR title and body become the squash commit message, so use the Conventional Commits format there too.
- Put every breaking marker in the PR title or body. The release reads the squash commit on `main`, not the branch commits. CI fails when a PR commit has a breaking marker missing from the PR title and body.

## Commit messages

Use https://www.conventionalcommits.org/en/v1.0.0/.

```
<type>(<scope>): <description>
```

- Scope is optional. Keep the first line at most 72 characters. Start the description lowercase and do not end it with a period.
- Allowed types: `feat`, `fix`, `chore`, `docs`, `style`, `refactor`, `perf`, `test`, `ci`, `build`, `revert`.
- Breaking change: put `!` before the colon (`feat(api)!: drop the old flag`) or add a `BREAKING CHANGE:` footer.
- A body and footers are optional.

Examples:

```
feat: add the task command
fix(rm): refuse to delete a dirty worktree
docs!: replace the install section
```

```
refactor: move the config reader

BREAKING CHANGE: the config key name changes.
```

The local hook `.githooks/commit-msg` checks the format. CI checks every commit in a PR and the PR title. Merge commits count: update a branch with `git rebase origin/main`, or give the merge a Conventional Commits message.

## CI checks

Every PR to `main` runs these checks. All are required before merge:

| Check | What it does |
|---|---|
| lint | `ruff format --check src/` and `ruff check src/` |
| build | Installs the package and runs `git-wt --version` |
| test | Runs `pytest` |
| commit-message check | Checks the Conventional Commits format on every PR commit and the PR title |
| conflict check | Fails when the PR has a conflict with `main` |
| secret scan | Runs gitleaks on the PR changes |

## Tests and lint locally

```bash
ruff format src/
ruff check src/
pytest --tb=short -q
```

## Release

1. A PR merges into `main` and CI passes.
2. The release pipeline scans all commits since the last release tag.
3. It picks the bump: a breaking change gives major, a `feat` gives minor, anything else gives patch.
4. It creates the tag `v<version>` and a GitHub Release with the built `dist/*` files.

The pipeline never pushes to `main`. The release version comes from the tag.
