from dataclasses import dataclass
from pathlib import Path


@dataclass()
class InitArgs:
    root: Path
    urls: tuple[str, ...]


@dataclass()
class TaskArgs:
    task_type: str
    number: str
    slug: str
    repos: tuple[str, ...]
    current_working_dir: str
    root: Path | None = None


@dataclass()
class ReviewArgs:
    target: tuple[str, ...]  # (PR link,) or (repo, branch)
    current_working_dir: str
    root: Path | None = None
