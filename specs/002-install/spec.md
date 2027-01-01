# Feature Specification: Homebrew Install

**Feature Branch**: `docs/002-install`

**Created**: 2027-01-01

**Status**: Draft

**Input**: Install `git-wt` on the Mac with Homebrew. Each version comes from the GitHub repo.

## Background

Today the Mac installs `git-wt` with `pipx` from a tag tarball. The dotfiles `git-wt` role does the install. The README shows the `pipx` line.

Homebrew is the Mac package manager. A Homebrew formula gives one install line, a version check, and `brew upgrade`.

## Command Surface

| Job | Command |
|---|---|
| Install | `brew install 0x56696B/tap/git-wt` |
| Upgrade | `brew upgrade git-wt` |
| Check | `git wt --version` |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Install with Homebrew on the Mac (Priority: P1)

The user runs one `brew install` line on a Mac with Homebrew. `git wt` works and reports the release version.

**Why this priority**: Installation starts every other job.

**Independent Test**: Run `brew install 0x56696B/tap/git-wt` on a Mac. Run `git wt --version`.

**Acceptance Scenarios**:

1. **Given** a Mac with Homebrew, **When** the user runs `brew install 0x56696B/tap/git-wt`, **Then** the tap is added, the formula installs, and `git wt --help` runs.
2. **Given** the install, **When** the user runs `git wt --version`, **Then** the version equals the GitHub Release tag without the `v`.

### User Story 2 - Get a new version from a GitHub Release (Priority: P1)

The release workflow publishes a GitHub Release. The tap workflow reads it and rewrites the formula. The user runs `brew upgrade git-wt`.

**Why this priority**: The user wants versions picked up from the GitHub repo.

**Independent Test**: Publish a test release. Run the tap workflow by hand. Check the formula diff.

**Acceptance Scenarios**:

1. **Given** a new release `vX.Y.Z` on GitHub, **When** the scheduled tap workflow runs, **Then** `Formula/git-wt.rb` names `X.Y.Z`, the release sdist URL and its SHA-256. No other file changes.
2. **Given** the formula already names the latest release, **When** the workflow runs, **Then** the tap gets no commit.
3. **Given** the formula names `X.Y.Z`, **When** the user runs `brew upgrade git-wt`, **Then** `git wt --version` prints `X.Y.Z`.
4. **Given** the release holds the wheel and the sdist, **When** the workflow runs, **Then** it picks the sdist `git_wt-<version>.tar.gz`, not the wheel.

### Edge Cases

- A GitHub Release has no sdist asset: the workflow stops and changes nothing.
- The sdist asset name does not match `git_wt-<tag>.tar.gz`: the workflow stops and changes nothing.
- The tap workflow fails: the formula stays at the old version. The next run tries again.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: On the Mac, `git-wt` MUST install with Homebrew from the `0x56696B/homebrew-tap` tap. The formula is `Formula/git-wt.rb`.
- **FR-002**: The install line MUST be `brew install 0x56696B/tap/git-wt`.
- **FR-003**: The formula MUST install the CLI only. The OMP plugin is out of scope.
- **FR-004**: The formula MUST install from the sdist asset `git_wt-<version>.tar.gz` on the GitHub Release `v<version>`. It MUST NOT use a moving branch or an unversioned archive.
- **FR-005**: The formula MUST check the sdist with the SHA-256 of the asset.
- **FR-006**: The formula MUST declare each Python dependency (click, pygit2, rich, result) as a checksummed resource. It MUST install with no dependency resolution.
- **FR-007**: The formula MUST use a Homebrew Python of version 3.12 or higher, as `pyproject.toml` requires.
- **FR-008**: The formula version MUST equal the GitHub Release tag without the `v`. `git wt --version` MUST print that version.
- **FR-009**: A scheduled workflow in the tap MUST read the latest `git-wt` GitHub Release. It MUST rewrite `Formula/git-wt.rb` to that version, URL and SHA-256.
- **FR-010**: The tap MUST NOT need a secret in the `git-wt` repo.
- **FR-011**: The tap workflow MUST change nothing when the formula already matches the latest release. It MUST exit non-zero on a missing sdist or a checksum failure.
- **FR-012**: The formula MUST pass `brew test git-wt` and `brew style`.
- **FR-013**: The dotfiles `git-wt` role MUST install with `brew install 0x56696B/tap/git-wt`.
- **FR-014**: The README MUST show the Homebrew install for the Mac and keep the `pipx` line for other systems.

### Key Entities

- **Formula**: `Formula/git-wt.rb` in the tap. Version, sdist URL, SHA-256 and Python resources.
- **Sdist asset**: `git_wt-<version>.tar.gz` on the GitHub Release `v<version>`.
- **Tap workflow**: scheduled job in `homebrew-tap` that rewrites the formula.

## Success Criteria *(mandatory)*

- **SC-001**: One line installs `git-wt` on a clean Mac: `brew install 0x56696B/tap/git-wt`.
- **SC-002**: A new GitHub Release gives a new formula version with no manual edit.
- **SC-003**: A tap workflow run with the same release changes no file.
- **SC-004**: Two installs of one version use the same files.

## Assumptions

- The Mac only. Other systems keep `pipx`.
- The tap repo `0x56696B/homebrew-tap` exists and holds `Formula/git-wt.rb`.
- The release workflow keeps attaching `dist/*` to the GitHub Release `v<version>`.
- Homebrew is installed on the Mac.
- Homebrew core is out of scope. The repo is under Homebrew's notability rule (0 stars, 0 forks, 1 watcher at 2027-01-01).
- The tap workflow runs on a schedule. A release can wait one schedule period for its formula.
- `pyproject.toml` keeps the four pinned dependencies.
- The release workflow does not change. It already bumps the version, tags `v<version>` and attaches `dist/*`.

## Resolved Questions

- **Q1**: A new spec, `specs/002-install/`, on its own branch. The workspace spec moves to `main` and points here.
- **Q2**: The formula lives in the tap repo `0x56696B/homebrew-tap`.
- **Q3**: The formula installs the sdist asset from the GitHub Release.
- **Q4**: A scheduled workflow in the tap reads the latest release. No secret in the `git-wt` repo.
- **Q5**: The formula installs the CLI only.
- **Q6**: The Mac uses Homebrew. The dotfiles role runs `brew install`. The README shows Homebrew for the Mac and keeps `pipx` for other systems.
