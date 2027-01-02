from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import pygit2 as pg
from result import Err, Ok, Result

from ...errors.git_auth_error import GitAuthError


class Status(StrEnum):
    CREATED = "created"
    PULLED = "pulled"
    REUSED = "reused"
    REPAIRED = "repaired"
    FAILED = "failed"
    NOT_STARTED = "not started"


_DONE = (Status.CREATED, Status.PULLED, Status.REUSED, Status.REPAIRED)
_STATUS_WIDTH = max(len(status) for status in Status)


@dataclass()
class RepoRow:
    repo: str
    path: Path
    branch: str = ""
    status: Status = Status.NOT_STARTED
    head: str = ""
    reason: str = ""


@dataclass()
class Report:
    rows: list[RepoRow]

    @property
    def failed(self) -> bool:
        return any(row.status is Status.FAILED for row in self.rows)

    @property
    def done(self) -> list[str]:
        return [row.repo for row in self.rows if row.status in _DONE]

    def format(self) -> str:
        """One line per repo: status, repo, worktree path, branch, HEAD, reason."""
        width = max((len(row.repo) for row in self.rows), default=0)
        lines = []
        for row in self.rows:
            fields = [f"{row.status:<{_STATUS_WIDTH}}", f"{row.repo:<{width}}", str(row.path), row.branch or "-", row.head or "-"]
            if row.reason:
                fields.append(" ".join(row.reason.split()))

            lines.append("  ".join(fields))

        if self.failed:
            failed = [row.repo for row in self.rows if row.status is Status.FAILED]
            not_started = [row.repo for row in self.rows if row.status is Status.NOT_STARTED]
            lines.append(
                f"done: {', '.join(self.done) or '-'}; failed: {', '.join(failed)}; not started: {', '.join(not_started) or '-'}",
            )

        return "\n".join(lines)


def run_rows(rows: list[RepoRow], step: Callable[[RepoRow], Result[Status, str]]) -> Report:
    """Run step for each repo in order. The first failure stops the run; later rows stay `not started`."""
    for row in rows:
        try:
            result = step(row)
        except (OSError, pg.GitError, GitAuthError) as e:
            result = Err(str(e) or "SSH authentication failed")

        match result:
            case Ok(status):
                row.status = status
            case Err(reason):
                row.status = Status.FAILED
                row.reason = reason
                break

    return Report(rows)
