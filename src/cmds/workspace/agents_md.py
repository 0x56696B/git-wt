"""The AGENTS.md files of a workspace and of its task and review folders."""

import os
import re
from pathlib import Path

WORKSPACE_GUIDE = """\
# Workspace Guide for AI Agents

This folder holds bare repos and one task folder per branch.

## Layout

- `repos/<repo>/` is a bare repo. Each branch is a git worktree at `repos/<repo>/<branch>`. A `/` in a branch name becomes `-` in the folder name.
- `main/` holds one symlink per repo. Each symlink points to the default-branch worktree, for example `main/<repo> -> ../repos/<repo>/main`.
- Each task folder, for example `BUG-123-short-summary/`, holds notes and one symlink per repo. Each symlink points to the task worktree `../repos/<repo>/<branch>`.
- Run git with `git -C repos/<repo> ...`, or inside a repo symlink of a task folder.
- Create clones and worktrees with `git-wt` only. Do not run `git worktree add` by hand.

## Rule: every task folder gets an AGENTS.md

The task-folder `AGENTS.md` lists the repo folders and points to the `AGENTS.md` of each repo. Do not copy repo `AGENTS.md` content into it.
"""

READ_ONLY_LINE = "This is a read-only PR review. Do not commit in this worktree."

_LIST_LINE = re.compile(r"\s*- `[^`\n]+/`")
_READ_LINE = re.compile(r"\s*Read `[^`\n]+/AGENTS\.md`")


def _list_line(repo: str) -> str:
    return f"- `{repo}/`"


def _read_line(repo: str) -> str:
    return f"Read `{repo}/AGENTS.md` before you do any work in a repo, when that file exists."


def _render_task_guide(branch: str, repos: list[str], read_only: bool) -> str:
    lines = [
        "# Agent Guide",
        "",
        f"The code for this task is in these folders. Each folder is a git worktree on branch `{branch}`:",
        "",
        *map(_list_line, repos),
        "",
        *map(_read_line, repos),
        "Run all code commands inside the repo folder.",
    ]
    if read_only:
        lines.append(READ_ONLY_LINE)

    return "\n".join(lines) + "\n"


def _insert_after(lines: list[str], pattern: re.Pattern[str] | None, text: str, newline: str) -> None:
    """Insert text after the last line that matches pattern; at the end when none does."""
    matches = (i + 1 for i in reversed(range(len(lines))) if pattern and pattern.match(lines[i]))
    index = next(matches, len(lines))
    if index and not lines[index - 1].endswith(("\n", "\r")):
        lines[index - 1] += newline

    lines.insert(index, text + newline)


def _extend_task_guide(content: str, repos: list[str], read_only: bool) -> str:
    """Add the lines of the repos that content does not list. No existing line changes."""
    newline = "\r\n" if "\r\n" in content else "\n"
    lines = content.splitlines(keepends=True)

    for repo in repos:
        listed = re.compile(rf"\s*- `{re.escape(repo)}/`")
        if any(listed.match(line) for line in lines):
            continue

        _insert_after(lines, _LIST_LINE, _list_line(repo), newline)
        _insert_after(lines, _READ_LINE, _read_line(repo), newline)

    if read_only and not any(line.rstrip("\r\n") == READ_ONLY_LINE for line in lines):
        _insert_after(lines, None, READ_ONLY_LINE, newline)

    return "".join(lines)


def write_workspace_guide(root: Path) -> None:
    """Write <root>/AGENTS.md when nothing is there."""
    path = root / "AGENTS.md"
    if not os.path.lexists(path):
        path.write_text(WORKSPACE_GUIDE, encoding="utf-8")


def write_task_guide(folder: Path, branch: str, repos: list[str], read_only: bool = False) -> None:
    """Write the AGENTS.md of a task or review folder, or add the lines of new repos to it."""
    path = folder / "AGENTS.md"
    if not os.path.lexists(path):
        path.write_text(_render_task_guide(branch, repos, read_only), encoding="utf-8")
        return

    # Bytes keep the line endings and any non-UTF-8 text of the existing lines
    content = path.read_bytes().decode("utf-8", errors="surrogateescape")
    extended = _extend_task_guide(content, repos, read_only)
    if extended != content:
        path.write_bytes(extended.encode("utf-8", errors="surrogateescape"))
