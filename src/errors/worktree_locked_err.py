from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorktreeLockedErr:
    path: Path

    @property
    def message(self) -> str:
        return f"{self.path} is locked; nothing was removed. Run `git worktree unlock {self.path}`, then try again"
