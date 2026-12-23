import os
import subprocess
import sys
import tempfile
import unittest
from os import path
from unittest.mock import patch

import pygit2

from zabbixci import ZabbixCI
from zabbixci.cache.cache import Cache
from zabbixci.cli import parse_cli
from zabbixci.handlers.synchronization import image_generation
from zabbixci.settings import ApplicationSettings

AUTHOR = pygit2.Signature("test", "test@localhost")


def fake_create_sized(image_path, destination, base_name, _file_type, sizes):
    """
    Replacement for ImageMagick, which is not available everywhere. Every "image"
    holds the contents of its source file.
    """
    with open(image_path, encoding="utf-8") as source:
        content = source.read()

    files = [f"{destination}/{base_name}_({size}).png" for size in sizes]

    for file in files:
        with open(file, "w", encoding="utf-8") as image:
            image.write(content)

    return files


class TestGenerateImages(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name

        self.remote = path.join(self.directory, "remote.git")
        self.repository = pygit2.init_repository(
            self.remote, bare=True, initial_head="main"
        )
        self.commit("main", {"images/source-icons/net/switch.svg": "v1"})

        patcher = patch.object(
            image_generation.ImagemagickHandler,
            "create_sized",
            side_effect=fake_create_sized,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def commit(self, branch: str, files: dict[str, str]):
        """
        Commit files to a branch on the remote
        """
        reference = self.repository.branches.local.get(branch)
        index = pygit2.Index()

        if reference:
            index.read_tree(reference.peel(pygit2.Tree))

        for file, content in files.items():
            blob = self.repository.create_blob(content.encode())
            index.add(pygit2.IndexEntry(file, blob, pygit2.enums.FileMode.BLOB))

        self.repository.create_commit(
            f"refs/heads/{branch}",
            AUTHOR,
            AUTHOR,
            "Test commit",
            index.write_tree(self.repository),
            [reference.target] if reference else [],
        )

    def read(self, branch: str, file: str) -> str | None:
        try:
            tree = self.repository.branches.local[branch].peel(pygit2.Tree)
            blob = tree[file]
        except KeyError:
            return None

        assert isinstance(blob, pygit2.Blob)  # noqa: S101
        return blob.data.decode()

    def generate(self, cache: str, image_type: str = "icon", **settings) -> bool:
        """
        Generate images without a Zabbix connection
        """
        application_settings = ApplicationSettings()
        application_settings.REMOTE = self.remote
        application_settings.CACHE_PATH = path.join(self.directory, cache)
        application_settings.ICON_SIZES = "24,48"
        application_settings.BACKGROUND_SIZES = "480"

        for key, value in settings.items():
            setattr(application_settings, key, value)

        Cache(application_settings.CACHE_PATH)
        zabbixci = ZabbixCI(application_settings)
        zabbixci.create_git()
        return zabbixci.generate_images(image_type)

    def test_generate_icons(self):
        self.assertTrue(self.generate("cache"))

        for size in (24, 48):
            self.assertEqual(
                self.read("main", f"images/icons/net/switch_({size}).png"), "v1"
            )

    def test_generate_backgrounds(self):
        self.commit("main", {"images/source-backgrounds/world.png": "v1"})

        self.assertTrue(self.generate("cache", "background"))
        self.assertEqual(self.read("main", "images/backgrounds/world_(480).png"), "v1")
        self.assertIsNone(self.read("main", "images/icons/net/switch_(24).png"))

    def test_no_changes(self):
        self.generate("cache")

        self.assertFalse(self.generate("other-cache"))

    def test_existing_push_branch(self):
        image = "images/icons/net/switch_(24).png"
        self.generate("cache", PUSH_BRANCH="develop")
        self.assertEqual(self.read("develop", image), "v1")
        self.assertIsNone(self.read("main", image))

        # A fresh cache starts on main, which does not have the generated images
        self.commit("develop", {"images/source-icons/net/switch.svg": "v2"})

        self.assertTrue(self.generate("other-cache", PUSH_BRANCH="develop"))
        self.assertEqual(self.read("develop", image), "v2")

    def test_dry_run(self):
        self.assertTrue(self.generate("cache", DRY_RUN=True))
        self.assertIsNone(self.read("main", "images/icons/net/switch_(24).png"))

        # Generated files that stay behind would be committed by the next run
        cache = pygit2.Repository(path.join(self.directory, "cache"))
        self.assertEqual(cache.status(), {})

    def test_cli(self):
        arguments = ["generate-icons", "--remote", self.remote]
        arguments += ["--cache-path", path.join(self.directory, "cache")]

        with self.assertRaises(SystemExit) as result:
            parse_cli(arguments)

        self.assertEqual(result.exception.code, 0)
        self.assertEqual(self.read("main", "images/icons/net/switch_(128).png"), "v1")


class TestCliWithoutZabbix(unittest.TestCase):
    def test_version_unreachable(self):
        environment = {k: v for k, v in os.environ.items() if "ZABBIX" not in k}
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "zabbixci.cli",
                "version",
                "--zabbix-url",
                "http://localhost:1",
            ],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

        self.assertIn("ZabbixAPI version Unknown", result.stdout)
        self.assertNotIn("AttributeError", result.stderr)
