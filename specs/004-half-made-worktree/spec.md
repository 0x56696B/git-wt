# Feature Specification: Repair a Half-Made Worktree

**Feature Branch**: `fix-half-made-worktree`

**Created**: 2027-01-01

**Status**: Draft

**Input**: A worktree whose files were never fully written counts as done on the next run. Fix it.

## Background

A run can fail or be stopped while it writes the files of a new worktree. The next run of the same line reports the worktree as `reused`. Files stay missing or cut short, and the user gets no warning.

A **half-made worktree** is a worktree that git knows, but whose checkout never finished.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A stopped run is repaired (Priority: P1)

A run is stopped while it makes a worktree. The user runs the same line again and gets a complete worktree.

**Why this priority**: Today the user works on missing files and does not know it.

**Independent Test**: Stop a run during checkout. Run the same line again. Compare the files with the branch.

**Acceptance Scenarios**:

1. **Given** a half-made worktree, **When** the user runs `init`, `task`, `review`, `add` or `pull` for it, **Then** the tool removes it, makes it again and prints `repaired`.
2. **Given** a worktree that git knows but whose folder was deleted, **When** the user runs the same command, **Then** the tool makes it again and prints `repaired`.
3. **Given** a half-made worktree with a git lock, **When** the user runs the same command, **Then** the tool removes nothing, says that the worktree is locked and exits non-zero.
4. **Given** a finished worktree, **When** the user runs the same command, **Then** the tool does not remove it.

### User Story 2 - A failed run leaves nothing half-made (Priority: P1)

Git cannot write the files, or the copy of ignored files fails. The same run removes what it made.

**Why this priority**: A broken folder must not look usable.

**Independent Test**: Make the checkout fail with a small file-size limit. Check that the folder is gone. Run the same line with no limit.

**Acceptance Scenarios**:

1. **Given** a checkout that fails, **When** the run ends, **Then** the folder, the worktree entry and a branch that this run made are gone, and the exit code is non-zero. A failed repair keeps the entry that existed before the run, without a folder.
2. **Given** a copy of ignored files that fails, **When** the run ends, **Then** the same removal happens.
3. **Given** the cause is fixed, **When** the user runs the same line, **Then** the job finishes with no manual cleanup.

### User Story 3 - Two runs do not damage each other (Priority: P2)

A second run starts while a first run still makes a worktree in the same repo.

**Why this priority**: Without this rule the repair could remove the work of a live run.

**Independent Test**: Hold a run in the middle of a checkout. Start a second run for the same repo.

**Acceptance Scenarios**:

1. **Given** a run that makes a worktree, **When** a second run starts for the same repo, **Then** the second run changes nothing, says that another run works there and exits non-zero.
2. **Given** a first run that was killed, **When** a second run starts, **Then** the second run is not blocked.

### Edge Cases

- The user edited files in a half-made worktree: the repair removes the edits.
- The branch already existed before the run: neither a failed run nor a repair deletes it.
- A repair of a worktree that the user made on purpose with no checkout: it counts as half-made and is made again.
- `add` is stopped during the copy of ignored files: the next `add` stops with an error, as today. The user deletes the folder.
- `task` is stopped during the copy of ignored files: the next `task` copies the missing files, as today.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST NOT report a half-made worktree as `reused` or as a success.
- **FR-002**: `init`, `task`, `review`, `add` and `pull` MUST remove and make again a half-made or missing worktree at the path they need. Edits in that folder are lost.
- **FR-003**: A repair MUST use an existing local branch and MUST NOT delete it.
- **FR-004**: The repair check MUST run before any other step in that worktree.
- **FR-005**: When a checkout or a copy of ignored files fails, the system MUST remove the folder, the worktree entry and a local branch that this run made. It MUST exit non-zero. During a repair, the entry existed before the run: the system MUST keep it without a folder, so that the next run repairs it and reuses its branch.
- **FR-006**: After a repair, `init`, `task` and `review` MUST show the status `repaired` and count the repo as done. `add` and `pull` MUST print `repaired` on stdout. `repaired` wins over `created`.
- **FR-007**: The system MUST NOT remove a finished worktree that an earlier run made and whose folder exists.
- **FR-008**: The system MUST NOT remove a locked worktree. It MUST say that the worktree is locked and exit non-zero. The tool itself never locks a worktree.
- **FR-009**: While a run makes or repairs a worktree, a second run for the same repo MUST stop before it checks or changes any worktree. It MUST say that another run works there. This guard MUST write no file and MUST end when the first run ends or is killed.
- **FR-010**: A repaired worktree from `add` or `task` MUST get the same ignored files as a new one. `init`, `review` and `pull` copy no ignored files today.
- **FR-011**: The removal of half-made worktrees is the only exception to FR-002 of `specs/001-workspace-command`.

### Key Entities

- **Half-made worktree**: git knows the worktree, but the checkout never finished.
- **Locked worktree**: a worktree that the user protected with `git worktree lock`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After a failed or killed checkout, one repeat of the same line gives a complete worktree with no manual cleanup, unless the user locked the worktree.
- **SC-002**: No run reports success for a worktree that misses checked-out files after a failed or killed checkout.
- **SC-003**: No finished worktree that an earlier run made is removed.

## Assumptions

- An interrupted clone is a separate bug and is out of scope.
- `task` keeps its current behaviour after a stop during the copy of ignored files.
- A half-made worktree holds no work that the user wants to keep.
