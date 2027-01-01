from dataclasses import dataclass

from ..exit_codes import ExitCode


@dataclass()
class WorkspaceErr:
    """A workspace command that stopped before its first change."""

    code: ExitCode
    message: str

    @classmethod
    def refused(cls, message: str) -> "WorkspaceErr":
        return cls(ExitCode.ERR_WORKSPACE_REFUSED, message)
