from ...errors.config_read_err import ConfigReadErr
from ...errors.copy_err import CopyErr
from ...errors.derived_branch_does_not_exist import DeriveBranchDoesNotExist
from ...errors.local_branch_exists_err import LocalBranchExistsErr
from ...errors.no_fast_forward_merge import NoFastForwardMerge
from ...errors.not_bare_repo_err import NotBareRepoErr
from ...errors.repo_busy_err import RepoBusyErr
from ...errors.worktree_already_exists import WorktreeAlreadyExistsErr
from ...errors.worktree_creation_err import WorktreeCreationErr
from ...errors.worktree_locked_err import WorktreeLockedErr

AddWorktreeError = (
    NotBareRepoErr
    | WorktreeCreationErr
    | WorktreeAlreadyExistsErr
    | DeriveBranchDoesNotExist
    | NoFastForwardMerge
    | LocalBranchExistsErr
    | ConfigReadErr
    | CopyErr
    | RepoBusyErr
    | WorktreeLockedErr
)
