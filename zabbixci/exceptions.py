class BaseZabbixCIError(Exception):
    pass


class GitError(BaseZabbixCIError):
    pass


class ZabbixError(BaseZabbixCIError):
    pass


class ZabbixIconMissingError(ZabbixError):
    pass


class GitMergeConflictError(GitError):
    """
    Raised when remote changes conflict with unpushed commits in the cache
    """
