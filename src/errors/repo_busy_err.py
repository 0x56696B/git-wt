from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RepoBusyErr:
    bare: Path

    @property
    def message(self) -> str:
        return f"another git-wt run works in {self.bare}; run this again when it ends"
