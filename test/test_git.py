import os
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from pygit2 import IndexEntry, RemoteCallbacks, Signature, init_repository
from pygit2.enums import FileMode, RepositoryState

from zabbixci.cache.cache import Cache
from zabbixci.exceptions import GitMergeConflictError
from zabbixci.git.git import Git
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbixci import ZabbixCI

REMOTE_CHANGES: dict[str, dict[str, str | None]] = {
    "modify": {"a": "remote\n"},
    "add": {"c": "remote\n"},
    "delete": {"b": None},
    "mixed": {"a": "remote\n", "b": None, "c": "remote\n"},
}


class TestGitCacheReuse(unittest.IsolatedAsyncioTestCase):
    """
    Reuse an existing cache after the remote changed, uses a local bare remote
    """

    def setUp(self):
        self.create_environment()

    def create_environment(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        self.settings = ApplicationSettings()
        self.settings.REMOTE = f"{tmp.name}/remote.git"
        self.settings.CACHE_PATH = f"{tmp.name}/cache"
        self.settings.GIT_AUTHOR_NAME = "test"
        self.settings.GIT_AUTHOR_EMAIL = "test@example.com"

        # Cache is a singleton, restore its path for the other tests
        previous = getattr(getattr(Cache, "_instance", None), "_cache_dir", None)
        if previous:
            self.addCleanup(Cache, previous)
        Cache(self.settings.CACHE_PATH)

        self.remote = init_repository(
            self.settings.REMOTE, bare=True, initial_head="main"
        )
        self.commit_remote({"a": "a\n", "b": "b\n"})
        self.git = self.open_cache()

    def open_cache(self) -> Git:
        return Git(self.settings.CACHE_PATH, RemoteCallbacks(), self.settings)

    def commit_remote(self, files: dict[str, str | None]):
        """
        Commit to the remote as someone else, None deletes the file
        """
        parents = [] if self.remote.head_is_unborn else [self.remote.head.target]
        index = self.remote.index
        for name, content in files.items():
            if content is None:
                index.remove(name)
            else:
                blob = self.remote.create_blob(content.encode())
                index.add(IndexEntry(name, blob, FileMode.BLOB))
        author = Signature("other", "other@example.com")
        return self.remote.create_commit(
            "refs/heads/main", author, author, "change", index.write_tree(), parents
        )

    def commit_cache(self, name: str, content: str):
        self.write_cache(name, content)
        self.git.add_all()
        self.git.commit("local change")

    def write_cache(self, name: str, content: str):
        with open(os.path.join(self.settings.CACHE_PATH, name), "w") as file:
            file.write(content)

    def read_cache(self, name: str) -> str:
        with open(os.path.join(self.settings.CACHE_PATH, name)) as file:
            return file.read()

    def run_git(self, *args: str):
        """
        Run the git command line in the cache, like a user would
        """
        config = [
            "user.name=test",
            "user.email=test@example.com",
            "commit.gpgsign=false",
        ]
        options = [option for value in config for option in ("-c", value)]
        subprocess.run(  # noqa: S603
            ["git", *options, *args],  # noqa: S607
            cwd=self.settings.CACHE_PATH,
            check=True,
            capture_output=True,
        )

    def assert_at_remote(self):
        self.assertEqual(
            self.git.get_current_revision(),
            self.remote.lookup_reference("refs/heads/main").target,
        )
        self.assertFalse(self.git.has_changes)
        self.assertFalse(self.git.ahead_of_remote)

    def create_zabbixci(self) -> ZabbixCI:
        """
        ZabbixCI instance on the current cache, with a Zabbix without any changes
        """
        for name in [
            "Cleanup",
            "TemplateHandler",
            "ImageHandler",
            "IconMapHandler",
            "ScriptHandler",
            "GlobalMacroHandler",
        ]:
            patcher = patch(f"zabbixci.zabbixci.{name}")
            handler = patcher.start().return_value
            self.addCleanup(patcher.stop)
            handler.import_file_changes.return_value = ([], [])
            handler.delete_file_changes.return_value = ([], [])

            if name == "TemplateHandler":
                handler.templates_to_cache = AsyncMock(return_value=[])

        self.settings.PULL_BRANCH = "main"
        self.settings.PUSH_BRANCH = "main"

        zabbixci = ZabbixCI(self.settings)
        zabbixci._zabbix = MagicMock()
        zabbixci._git = self.git
        return zabbixci

    def break_cache(self):
        """
        Leave the cache like a failed fast-forward did: new files, old commit
        """
        self.git.fetch(self.settings.REMOTE)
        remote_id = self.git.lookup_reference("refs/remotes/origin/main").target
        self.git.checkout_tree(self.git.get(remote_id))
        self.assertTrue(self.git.has_changes)

    def test_fast_forward(self):
        for name, files in REMOTE_CHANGES.items():
            with self.subTest(name):
                self.create_environment()
                self.commit_remote(files)
                self.git = self.open_cache()

                with self.assertNoLogs(level="ERROR"):
                    self.git.pull(self.settings.REMOTE)

                self.assert_at_remote()
                self.git.push(self.settings.REMOTE)

    def test_merge_keeps_both_parents(self):
        self.commit_cache("local", "local\n")
        local_id = self.git.get_current_revision()
        remote_id = self.commit_remote({"a": "remote\n"})

        self.git.pull(self.settings.REMOTE)

        merge = self.git.get(self.git.get_current_revision())
        self.assertEqual(merge.parent_ids, [local_id, remote_id])
        self.assertFalse(self.git.has_changes)

        self.git.push(self.settings.REMOTE)
        self.assertEqual(self.remote.head.target, merge.id)

    async def test_merge_conflict_is_resolved_with_git(self):
        self.commit_cache("a", "local\n")
        local_id = self.git.get_current_revision()
        self.commit_remote({"a": "remote\n"})

        # The conflict must survive any following run
        for action in ["push", "push", "pull"]:
            with self.subTest(action), self.assertRaises(GitMergeConflictError):
                await getattr(self.create_zabbixci(), action)()

            self.assertEqual(self.git.get_current_revision(), local_id)
            self.assertIn("<<<<<<<", self.read_cache("a"))
            self.assertIn("a", self.git.status())

        # Resolve it like a user would
        self.write_cache("a", "resolved\n")
        self.run_git("add", "a")
        self.run_git("commit", "--no-edit")
        self.assertEqual(self.git._repository.state(), RepositoryState.NONE)

        await self.create_zabbixci().push()

        self.assertEqual(self.remote.head.target, self.git.get_current_revision())
        self.assertEqual(self.read_cache("a"), "resolved\n")

    async def test_run_after_remote_change(self):
        for action in ["pull", "push"]:
            for broken in [False, True]:
                for name, files in REMOTE_CHANGES.items():
                    with self.subTest(name, action=action, broken=broken):
                        self.create_environment()
                        self.commit_remote(files)
                        if broken:
                            self.break_cache()

                        with self.assertNoLogs(level="ERROR"):
                            await getattr(self.create_zabbixci(), action)()

                        self.assert_at_remote()

    async def test_pull_discards_conflicting_commit(self):
        self.commit_cache("a", "local\n")
        self.commit_remote({"a": "remote\n"})

        with self.assertNoLogs(level="ERROR"):
            await self.create_zabbixci().pull()

        self.assert_at_remote()
        self.assertEqual(self.read_cache("a"), "remote\n")
