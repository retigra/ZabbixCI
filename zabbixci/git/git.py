import logging
import os

from pygit2 import (
    Commit,
    Diff,
    GitError,
    Oid,
    RemoteCallbacks,
    Signature,
    clone_repository,
)
from pygit2.enums import MergeAnalysis, RepositoryState, ResetMode
from pygit2.repository import Repository

from zabbixci.cache.cache import Cache
from zabbixci.exceptions import GitMergeConflictError
from zabbixci.git.credentials import RemoteCallbacksSecured
from zabbixci.settings import ApplicationSettings

logger = logging.getLogger(__name__)


class Git:
    _repository: Repository
    author: Signature
    _git_cb = None
    settings: ApplicationSettings

    def __init__(
        self,
        path: str,
        callbacks: RemoteCallbacks,
        settings: ApplicationSettings,
        **kwargs,
    ):
        """
        Initialize the git repository
        """
        self.settings = settings
        self._git_cb = callbacks
        self.author = Signature(
            self.settings.GIT_AUTHOR_NAME, self.settings.GIT_AUTHOR_EMAIL
        )

        if not os.path.exists(path):
            Cache.makedirs(path)

            self._repository = clone_repository(
                self.settings.REMOTE,
                path,
                callbacks=self._git_cb,
                **kwargs,
            )
        else:
            self._repository = Repository(path)

    @property
    def has_changes(self):
        """
        Check if the repository has changes, returns True if there are changes, False otherwise
        """
        return len(self._repository.status()) > 0

    @property
    def ahead_of_remote(self):
        """
        Check if the repository is ahead of the remote repository
        """
        branch = self._repository.head.shorthand
        try:
            remote_id = self._repository.lookup_reference(
                f"refs/remotes/origin/{branch}"
            ).target

            return self._repository.head.target != remote_id
        except KeyError:
            # Remote branch does not exist, we must push our state to the remote
            return True

    @property
    def current_branch(self):
        """
        Get the current branch
        """
        return self._repository.head.shorthand

    @property
    def is_empty(self):
        """
        Check if the repository is empty
        """
        return self._repository.is_empty

    def _mark_agent_active(self):
        if isinstance(self._git_cb, RemoteCallbacksSecured):
            self._git_cb.mark_agent_active()

    def get_current_revision(self):
        """
        Get the current revision
        """
        return self._repository.head.target

    def diff(self, *args, **kwargs) -> Diff:
        """
        Get the diff of the repository
        """
        return self._repository.diff(*args, **kwargs)

    def status(self, *args, **kwargs) -> dict[str, int]:
        """
        Get the status of the repository
        """
        return self._repository.status(*args, **kwargs)

    def switch_branch(self, branch: str):
        """
        Switch to a branch, if the branch does not exist, create it
        """
        if not self._repository.branches.local.get(branch):
            self.create_branch(branch)

        local_branch = self._repository.branches.local[branch]

        self._repository.checkout(local_branch)
        self._repository.head.set_target(local_branch.target)
        logger.debug("Switched to branch %s", branch)

    def create_branch(self, branch: str):
        """
        Create a branch
        """
        try:
            peel = None
            try:
                # Check for remote branch and base the new branch on it
                remote_branch = self._repository.branches.remote.get(f"origin/{branch}")

                if remote_branch:
                    logger.debug(
                        "Found remote branch %s, basing local branch off it", branch
                    )
                    peel = remote_branch.peel(None)
            except GitError:
                logger.exception("Fetching remote branch %s failed", branch)

            if not peel:
                peel = self._repository.head.peel(None)
                logger.debug(
                    "Remote branch %s does not exist, basing local branch off HEAD",
                    branch,
                )

            if not isinstance(peel, Commit):
                raise GitError("Cannot create branch, HEAD is not a commit")

            self._repository.branches.local.create(
                branch,
                peel,
            )
        except Exception as e:
            logger.error("Failed to create branch: %s", e)

    def add_all(self):
        """
        Add all changes to the index
        """
        index = self._repository.index
        index.add_all()
        index.write()

    def reset(self, *args, **kwargs):
        """
        Reset the repository
        """
        self._repository.reset(*args, **kwargs)

    def ensure_no_merge_in_progress(self):
        """
        Raise when the cache holds an unfinished merge, so that we never overwrite
        a conflict the user still has to resolve
        """
        if self._repository.state() == RepositoryState.NONE:
            return

        path = self._repository.workdir

        raise GitMergeConflictError(
            f"The cache has an unfinished merge in {path}. Inspect it with "
            "`git status`, resolve any conflicts, then run `git add` and "
            "`git commit` in that directory and try again. To discard all local "
            "changes instead, run `zabbixci clearcache`"
        )

    def discard_changes(self):
        """
        Restore tracked files to HEAD and drop leftovers of an interrupted run,
        untracked files are preserved
        """
        if self._repository.head_is_unborn:
            return

        self._repository.reset(self._repository.head.target, ResetMode.HARD)
        self._repository.state_cleanup()

    def fetch(self, remote_url: str):
        """
        Fetch the changes from the remote repository
        """
        if "origin" not in self._repository.remotes.names():
            self._repository.remotes.create("origin", remote_url)

        remote = self._repository.remotes["origin"]

        remote.fetch(callbacks=self._git_cb)
        self._mark_agent_active()

    def lookup_reference(self, name: str):
        return self._repository.lookup_reference(name)

    def commit(self, message: str, merge_parents: list[Oid] | None = None):
        """
        Commit current index to the repository, merge_parents are recorded as
        additional parents next to HEAD
        """
        index = self._repository.index
        index.write()

        tree = index.write_tree()

        self._repository.create_commit(
            "HEAD",
            self.author,
            self.author,
            message,
            tree,
            (
                [self._repository.head.target, *(merge_parents or [])]
                if not self._repository.head_is_unborn
                else []
            ),
        )

    def clean(self):
        """
        Restore the repository to HEAD and remove all untracked files
        """
        if self._repository.head_is_unborn:
            # There is no commit to restore, only unstage the files
            self._repository.index.clear()
            self._repository.index.write()
        else:
            self.discard_changes()

        # Any remaining untracked files will be removed
        changes = self._repository.status()

        for file in changes:
            os.remove(f"{self._repository.workdir}/{file}")

    def push(self, remote_url: str, branch: str | None = None):
        """
        Push the changes to the remote repository
        """
        remote = self._repository.remotes["origin"]

        if not branch:
            branch = self._repository.head.shorthand

        if not remote:
            remote = self._repository.remotes.create("origin", remote_url)

        remote.push([f"refs/heads/{branch}"], callbacks=self._git_cb)
        self._mark_agent_active()

    def force_push(self, specs: list[str], remote_url: str):
        """
        Force push the changes to the remote repository
        """
        remote = self._repository.remotes["origin"]

        if not remote:
            remote = self._repository.remotes.create("origin", remote_url)

        remote.push(specs, callbacks=self._git_cb)
        self._mark_agent_active()

    def merge_ff(self, oid: Oid):
        """
        Fast-forward the current branch to the given commit id
        """
        self.checkout_tree(self.get(oid))
        self._repository.head.set_target(oid)

    def checkout_tree(self, treeish):
        """
        Checkout the given treeish
        """
        self._repository.checkout_tree(treeish)

    def get(self, oid):
        """
        Get an object from the repository by its OID
        """
        return self._repository.get(oid)

    def merge_analysis(self, oid):
        """
        Perform a merge analysis with the given OID
        """
        return self._repository.merge_analysis(oid)

    def pull(self, remote_url: str, branch: str | None = None):
        """
        Pull the changes from the remote repository, merge them with the local repository
        """
        remote = self._repository.remotes["origin"]

        if not branch:
            branch = self._repository.head.shorthand

        if not remote:
            remote = self._repository.remotes.create("origin", remote_url)

        remote.fetch(callbacks=self._git_cb)
        self._mark_agent_active()

        remote_id = self.lookup_reference(f"refs/remotes/origin/{branch}").target

        merge_result, _merge_pref = self.merge_analysis(remote_id)

        if merge_result & MergeAnalysis.UP_TO_DATE:
            logger.debug("Already up to date")
            return

        # A fast-forward is also flagged as NORMAL, so it must be handled first
        if merge_result & MergeAnalysis.FASTFORWARD:
            self.merge_ff(remote_id)
            return

        if merge_result & MergeAnalysis.NORMAL:
            self._repository.merge(remote_id)

            if self._repository.index.conflicts:
                logger.error(
                    "Changes on remote branch %s conflict with unpushed commits "
                    "in the cache",
                    branch,
                )
                # Leave the conflict in place, to be resolved using git
                self.ensure_no_merge_in_progress()

            self.commit("Merge changes", merge_parents=[remote_id])
            self._repository.state_cleanup()

    @staticmethod
    def print_diff(diff, invert=False):
        """
        Pretty log the diff object, green for additions, red for deletions
        """
        for patch in diff:
            log_entry = f"Diff: {patch.delta.new_file.path}\n"

            for hunk in patch.hunks:
                for line in hunk.lines:
                    if (line.origin == "+" and not invert) or (
                        line.origin == "-" and invert
                    ):
                        log_entry += f"\033[92m+{line.content}\033[0m"
                    elif (line.origin == "-" and not invert) or (
                        line.origin == "+" and invert
                    ):
                        log_entry += f"\033[91m-{line.content}\033[0m"
                    else:
                        log_entry += line.content

            logger.debug(log_entry)
