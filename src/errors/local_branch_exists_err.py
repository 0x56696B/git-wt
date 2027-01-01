from dataclasses import dataclass


@dataclass()
class LocalBranchExistsErr:
    branch_name: str
