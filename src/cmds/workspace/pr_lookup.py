"""Turn a GitHub or Azure DevOps PR link into its repo, number, source branch and title."""

import json
import re
import subprocess
from dataclasses import dataclass

from result import Err, Ok, Result

_AZURE_LINK = re.compile(
    r"https?://(?:[^@/]+@)?(?P<organization>dev\.azure\.com/[^/]+|[^./]+\.visualstudio\.com)"
    r"(?:/[^/]+)*?/_git/(?P<repo>[^/]+)/pullrequest/(?P<number>[0-9]+)(?:[/?#].*)?",
    re.IGNORECASE,
)
_GITHUB_LINK = re.compile(r"https?://[^/]+/[^/]+/(?P<repo>[^/]+)/pull/(?P<number>[0-9]+)(?:[/?#].*)?")


@dataclass()
class PrLink:
    url: str
    repo: str
    number: str
    organization: str | None = None  # Azure DevOps organization URL; None for GitHub


@dataclass()
class PullRequest:
    branch: str
    title: str
    from_fork: bool


def parse_pr_url(url: str) -> PrLink | None:
    if match := _AZURE_LINK.fullmatch(url):
        return PrLink(url, match["repo"], match["number"], f"https://{match['organization']}")

    if match := _GITHUB_LINK.fullmatch(url):
        return PrLink(url, match["repo"], match["number"])

    return None


def _run_tool(command: list[str]) -> Result[str, str]:
    try:
        process = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    except OSError as e:
        return Err(f"cannot run {command[0]}: {e}")

    if process.returncode != 0:
        return Err(process.stderr.strip() or process.stdout.strip() or f"{command[0]} exited with {process.returncode}")

    return Ok(process.stdout)


def lookup_pr(link: PrLink) -> Result[PullRequest, str]:
    """Ask the host tool, `gh` or `az`, which must be installed and signed in."""
    if link.organization is None:
        command = ["gh", "pr", "view", link.url, "--json", "headRefName,title,isCrossRepository"]
    else:
        command = ["az", "repos", "pr", "show", "--id", link.number, "--organization", link.organization]
        command += ["--detect", "false", "--output", "json"]

    match _run_tool(command):
        case Err(_) as err:
            return err
        case Ok(output):
            pass

    try:
        data = json.loads(output)
        if link.organization is None:
            return Ok(PullRequest(data["headRefName"], data["title"], data["isCrossRepository"]))

        branch = data["sourceRefName"].removeprefix("refs/heads/")
        return Ok(PullRequest(branch, data["title"], data.get("forkSource") is not None))

    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return Err(f"unexpected output from {command[0]}")
