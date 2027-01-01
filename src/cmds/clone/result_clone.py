from ...errors.clone_err import CloneErr
from ...errors.directory_not_empty import DirectoryNotEmpty
from ...errors.path_cannot_be_file import PathCannotBeFile
from ...errors.worktree_creation_err import WorktreeCreationErr

CloneRepositoryErr = PathCannotBeFile | DirectoryNotEmpty | WorktreeCreationErr | CloneErr
