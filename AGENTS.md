# AGENTS.md

Guidance for AI agents that work in this repo.

## Work rules

- Make one branch for each change. Branch from `origin/main`.
- Send each change through a PR to `main`. Do not push to `main` directly.
- Merge with squash and merge. Use a Conventional Commits PR title and body, because they become the squash commit.
- Repeat every breaking marker from the branch commits in the PR title or body. The release reads the squash commit on `main`. CI fails when a marker is missing.
- Follow `specs/003-contribution-flow/spec.md` for the full flow.

## Commit messages

Use https://www.conventionalcommits.org/en/v1.0.0/.

```
<type>(<scope>): <description>
```

- Types: `feat`, `fix`, `chore`, `docs`, `style`, `refactor`, `perf`, `test`, `ci`, `build`, `revert`.
- Scope is optional. First line is at most 72 characters. Description starts lowercase with no trailing period.
- Breaking change: `!` before the colon or a `BREAKING CHANGE:` footer.
- Body and footers are optional.

The local hook `.githooks/commit-msg` checks this format. Enable it with `git config core.hooksPath .githooks`.

## CI on PRs

Required checks: lint, build, test, commit-message check, conflict check and gitleaks secret scan. Do not merge until all pass.

Run the local checks before you push:

```bash
ruff format src/
ruff check src/
pytest --tb=short -q
```

## Release

A merge to `main` with green CI starts the release pipeline. It scans all commits since the last release tag. A breaking change gives a major bump, a `feat` gives minor, and anything else gives patch. It creates the tag `v<version>` and a GitHub Release with `dist/*`. It pushes nothing to `main`. The version comes from the tag.

## Specs

- `specs/001-workspace-command/spec.md`: workspace command.
- `specs/002-install/spec.md`: Homebrew install.
- `specs/003-contribution-flow/spec.md`: commit rules, PR flow, CI checks and release.
