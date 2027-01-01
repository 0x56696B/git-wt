"""Conventional Commits rules for the CI commit check and the release bump.

Both commands use one breaking-change test, so the PR gate and the release cannot
disagree. Rules: specs/003-contribution-flow/spec.md.

    check         CI: validate the messages of the event that triggered the run.
    hook          Local commit-msg hook: validate the message on stdin.
    next-version  Release: print `version=X.Y.Z` for HEAD from its tags and commits.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

TYPES = ("feat", "fix", "chore", "docs", "style", "refactor", "perf", "test", "ci", "build", "revert")
MAX_SUBJECT = 72

SUBJECT = re.compile(rf"(?:{'|'.join(TYPES)})(?:\([^()]+\))?!?: (?P<description>\S.*)")
SQUASH_SUFFIX = re.compile(r" \(#\d+\)$")
BANG = re.compile(r"[A-Za-z]+(?:\([^()\n]*\))?!:")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE:", re.MULTILINE)
FEAT = re.compile(r"feat(?:\([^()\n]*\))?:")
RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8", errors="replace").stdout


def commits(revisions: str) -> list[list[str]]:
    """[short id, full message] of every commit in a revision range."""
    log = git("log", "-z", "--format=%h%n%B", revisions)
    return [record.split("\n", 1) for record in log.split("\0")[:-1]]


def is_breaking(message: str) -> bool:
    return bool(BANG.match(message) or BREAKING_FOOTER.search(message))


def format_errors(message: str) -> list[str]:
    lines = message.rstrip().splitlines() or [""]
    subject = lines[0].rstrip()
    errors = []
    match = SUBJECT.fullmatch(subject)
    if not match:
        errors.append(f"expected `<type>(<scope>): <description>` with a type of {', '.join(TYPES)}")
    else:
        if match["description"][0].isupper():
            errors.append("the description must start lowercase")
        if subject.endswith("."):
            errors.append("the description must not end with a period")
    if len(subject) > MAX_SUBJECT:
        errors.append(f"the first line has {len(subject)} characters; the limit is {MAX_SUBJECT}")
    if len(lines) > 1 and lines[1].strip():
        errors.append("a blank line must separate the first line from the body")
    return errors


def check() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    failures = []
    if os.environ["GITHUB_EVENT_NAME"] == "pull_request":
        pr = event["pull_request"]
        title = pr["title"]
        found = commits(f"{pr['base']['sha']}..{pr['head']['sha']}")
        # The squash commit on main comes from the PR title and body; the release reads only main.
        if any(is_breaking(message) for _, message in found) and not is_breaking(f"{title}\n\n{pr['body'] or ''}"):
            failures.append("a commit has a breaking marker: add `!` to the PR title or a `BREAKING CHANGE:` footer to the PR body")
        checked = [(f"commit {sha}", message) for sha, message in found] + [("PR title", title)]
    else:
        head = event["head_commit"]
        subject, newline, body = head["message"].partition("\n")
        # A squash merge appends " (#<PR>)" to the title.
        checked = [(f"commit {head['id'][:7]}", SQUASH_SUFFIX.sub("", subject) + newline + body)]

    for label, message in checked:
        first_line = message.split("\n", 1)[0]
        failures += [f"{label} `{first_line}`: {error}" for error in format_errors(message)]

    if failures:
        for failure in failures:
            print(f"::error::{failure}")
        sys.exit(1)
    print(f"{len(checked)} message(s) follow the rules")


def hook() -> None:
    message = sys.stdin.read()
    errors = format_errors(message)
    if errors:
        first_line = message.split("\n", 1)[0]
        sys.exit("\n".join([f"Invalid commit message: {first_line}", *(f"- {error}" for error in errors)]))


def next_version() -> None:
    tags = git("tag", "--merged", "HEAD", "--list", "v*", "--sort=-v:refname").split()
    last = next(filter(None, map(RELEASE_TAG.fullmatch, tags)), None)
    major, minor, patch = map(int, last.groups()) if last else (0, 0, 0)
    messages = [message for _, message in commits(f"{last[0]}..HEAD" if last else "HEAD")]
    if not messages:
        sys.exit(f"::error::HEAD is already released as {last[0]}")

    if any(map(is_breaking, messages)):
        bump, version = "major", f"{major + 1}.0.0"
    elif any(map(FEAT.match, messages)):
        bump, version = "minor", f"{major}.{minor + 1}.0"
    else:
        bump, version = "patch", f"{major}.{minor}.{patch + 1}"
    if git("tag", "--list", f"v{version}"):
        sys.exit(f"::error::tag v{version} already exists: release stopped")

    since = last[0] if last else "no release tag"
    print(f"{bump} bump over {since} ({len(messages)} commits): v{version}", file=sys.stderr)
    print(f"version={version}")


if __name__ == "__main__":
    {"check": check, "hook": hook, "next-version": next_version}[sys.argv[1]]()
