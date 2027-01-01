# Feature Specification: Contribution Flow

**Feature Branch**: `docs/003-contribution-flow`

**Created**: 2027-01-01

**Status**: Draft

**Input**: Define the contribution flow for `git-wt`. Commits follow Conventional Commits 1.0.0. Each change goes on its own branch and through a PR. CI checks every PR. A release publishes a new version after each merge to `main`.

## Background

The repo has a local commit hook (`.githooks/commit-msg`) and a CI workflow (`.github/workflows/ci.yaml`). The release workflow (`.github/workflows/release.yml`) reads only the merge commit first line. The `main` ruleset blocks the release bot push, so the release step fails.

The repo has no `AGENTS.md` and no `CONTRIBUTING.md`. This spec defines the commit rules, the PR flow, the CI checks and the release rules. It does not change the workflows. A later change applies them.

## Commit Rules

Commit messages follow https://www.conventionalcommits.org/en/v1.0.0/.

- Format: `<type>(<scope>): <description>`. The scope is optional.
- Allowed types: `feat`, `fix`, `chore`, `docs`, `style`, `refactor`, `perf`, `test`, `ci`, `build`, `revert`.
- The description starts lowercase and has no trailing period. The first line is at most 72 characters.
- A `!` before the colon marks a breaking change, for example `feat(api)!: drop the old flag`.
- A `BREAKING CHANGE:` footer marks a breaking change.
- A body and footers are optional.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Open a PR for one change (Priority: P1)

The contributor makes one branch for one change. The contributor commits with Conventional Commits messages. The contributor opens a PR to `main`.

**Why this priority**: Every change enters `main` through a PR.

**Independent Test**: Make a branch, commit, open a PR. Check that CI runs.

**Acceptance Scenarios**:

1. **Given** a change, **When** the contributor commits with a valid message, **Then** the local hook accepts it and the PR commit check passes.
2. **Given** a change, **When** the contributor commits with an invalid message, **Then** the local hook refuses the commit and the PR commit check fails.

### User Story 2 - Merge a PR after CI passes (Priority: P1)

CI checks the PR. The checks cover code, commit messages, conflicts and secrets. All checks are required before merge.

**Why this priority**: The checks stop broken changes and secrets from entering `main`.

**Independent Test**: Open a PR with one bad check for each gate. Each gate blocks the merge.

**Acceptance Scenarios**:

1. **Given** a PR with a failing test, **When** CI runs, **Then** the test check fails and the PR cannot merge.
2. **Given** a PR that conflicts with `main`, **When** CI runs, **Then** the conflict check fails and the PR cannot merge.
3. **Given** a PR with a committed secret, **When** CI runs, **Then** the secret check fails and the PR cannot merge.
4. **Given** a PR with one invalid commit message, **When** CI runs, **Then** the commit-message check fails and the PR cannot merge.
5. **Given** a PR with all checks green and an approving review, **When** the PR merges, **Then** the merge uses squash and merge.
6. **Given** a PR with a breaking commit whose PR title and body lack the marker, **When** CI runs, **Then** the commit-message check fails and the PR cannot merge.

### User Story 3 - Release a new version after merge (Priority: P1)

A merge to `main` starts the release pipeline. The pipeline reads the history since the last release tag. It picks the bump level and publishes the version.

**Why this priority**: Each merge to `main` gives one new version.

**Independent Test**: Merge a PR with a breaking commit, one with a `feat` commit and one with a `fix` commit. Check the tag and release for each.

**Acceptance Scenarios**:

1. **Given** a merge with at least one breaking change since the last release tag, **When** the release runs, **Then** the major version increments and the minor and patch versions become 0.
2. **Given** a merge with no breaking change and at least one `feat` since the last release tag, **When** the release runs, **Then** the minor version increments and the patch version becomes 0.
3. **Given** a merge with only other commit types since the last release tag, **When** the release runs, **Then** the patch version increments.
4. **Given** a new version, **When** the release runs, **Then** it creates the tag `v<version>` and a GitHub Release with `dist/*`. It pushes nothing to `main`.
5. **Given** a tag already exists for the computed version, **When** the release runs, **Then** it stops and reports the tag.

### Edge Cases

- No release tag exists: the pipeline scans the full history on `main`.
- CI fails on the merge commit: the release does not run.
- The release pipeline is not triggered by its own tag: the tag creation does not start a second release.
- A breaking marker is in the commit body, not the first line: the pipeline finds it.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every commit message MUST follow Conventional Commits 1.0.0 with the allowed types in this spec.
- **FR-002**: The first commit line MUST be at most 72 characters and the scope MUST be optional.
- **FR-003**: A `!` before the colon or a `BREAKING CHANGE:` footer MUST mark a breaking change.
- **FR-004**: Each change MUST be on its own branch. The branch merges to `main` through a PR.
- **FR-005**: PRs to `main` MUST merge with squash and merge.
- **FR-006**: CI MUST run on every PR to `main`. CI MUST also run on each push to `main`.
- **FR-007**: CI MUST run these checks: lint (`ruff format --check` and `ruff check`), build, test, commit-message check, conflict check and gitleaks secret scan.
- **FR-008**: The commit-message check MUST check every commit in the PR.
- **FR-009**: The conflict check MUST fail when the PR cannot merge with `main` without a conflict.
- **FR-010**: The secret check MUST run gitleaks on the PR changes.
- **FR-011**: All checks in FR-007 MUST be required status checks on `main`.
- **FR-012**: A merge to `main` after a green CI run MUST start the release pipeline.
- **FR-013**: The release pipeline MUST scan all commits on `main` since the last release tag. It MUST NOT scan only the merge commit first line.
- **FR-014**: The bump MUST be major when the scanned history has at least one breaking change, minor when it has at least one `feat`, and patch for all other cases.
- **FR-015**: The release pipeline MUST create `v<version>`, build `dist/*` and create the GitHub Release. It MUST NOT push to `main`.
- **FR-016**: The version in the release MUST come from the tag.
- **FR-017**: `git wt --version` MUST print the released version without the `v`.
- **FR-018**: `AGENTS.md` and `CONTRIBUTING.md` MUST state the commit rules and the contribution flow.
- **FR-019**: The local commit hook MUST accept the same commit format as FR-001 and FR-002.
- **FR-020**: The squash commit message MUST keep every breaking marker from the PR commits. The PR title or PR body MUST carry each breaking marker.
- **FR-021**: The commit-message check MUST fail when a PR commit has a breaking marker and the PR title and body lack it.

### Key Entities

- **Commit message**: A Conventional Commits message. Type, optional scope, optional `!`, description, optional body and footers.
- **PR checks**: The required CI jobs on a PR.
- **Release tag**: `v<major>.<minor>.<patch>`. The source of the release version.
- **GitHub Release**: The release object with `dist/*` assets.

## Success Criteria *(mandatory)*

- **SC-001**: A commit that breaks the format fails the local hook and the PR check.
- **SC-002**: A PR cannot merge while any required check fails.
- **SC-003**: Every merge to `main` gives one new tag and one GitHub Release.
- **SC-004**: The release pipeline succeeds under the `main` ruleset with no bypass.
- **SC-005**: A breaking change anywhere in the history since the last tag gives a major bump.

## Assumptions

- The workflows change in a later branch. This spec defines the required behavior.
- The code changes in a later branch to read the version from the tag (FR-016, FR-017).
- GitHub secret scanning stays as a second layer. gitleaks is the CI gate.
- The `main` ruleset keeps its pull request rule. The release pipeline needs no bypass.
- The existing ruleset allows squash merges only.
- `dist/*` stays the release asset set.
- The workflow files stay in `.github/workflows/`.

## Resolved Questions

- **Q1**: This branch holds docs and spec only. The workflows come later.
- **Q2**: The spec lives at `specs/003-contribution-flow/spec.md`.
- **Q3**: The branch is `docs/003-contribution-flow`, from `origin/main`.
- **Q4**: The release pipeline scans all commits since the last release tag for `!` or a `BREAKING CHANGE:` footer.
- **Q5**: The release pipeline tags and publishes only. It pushes nothing to `main`. The version comes from the tag.
- **Q6**: CI runs lint, build, test, commit-message check, conflict check and gitleaks secret scan. All are required.
- **Q7**: Commit rules keep the 11 types, allow `!` and `BREAKING CHANGE:` footers, keep the scope optional and cap the subject at 72 chars.
