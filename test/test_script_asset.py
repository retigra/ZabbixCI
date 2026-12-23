import os
import tempfile
import unittest
from unittest.mock import MagicMock

from zabbixci.assets.script import Script, script_filename
from zabbixci.cache.cache import Cache
from zabbixci.handlers.synchronization.script_synchronization import ScriptHandler
from zabbixci.settings import ApplicationSettings

FIELDS = [
    field
    for field in Script.__annotations__
    if field not in ("scriptid", "settings", "parameters")
]


class TestScriptAsset(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.settings = ApplicationSettings()
        self.settings.CACHE_PATH = directory.name
        self.settings.SYNC_SCRIPTS = True

        # Cache is a singleton, restore its path for the other tests
        previous = getattr(getattr(Cache, "_instance", None), "_cache_dir", None)
        if previous:
            self.addCleanup(Cache, previous)
        Cache(self.settings.CACHE_PATH)

        self.zabbix = MagicMock()
        self.handler = ScriptHandler(self.zabbix, self.settings)

    def export(self, *scripts: tuple[str, str]) -> list[Script]:
        self.zabbix.get_scripts.return_value = [
            {
                **dict.fromkeys(FIELDS, ""),
                "scriptid": str(index),
                "menu_path": menu_path,
                "name": name,
            }
            for index, (menu_path, name) in enumerate(scripts, 1)
        ]
        return self.handler.script_to_cache()

    def file(self, script: Script) -> str:
        return os.path.join(
            self.settings.CACHE_PATH, "scripts", script.menu_path, script.filename
        )

    def test_filename(self):
        self.assertEqual(script_filename("Ping"), "Ping.yaml")
        self.assertEqual(script_filename("a_b"), "a_b.yaml")
        self.assertRegex(script_filename("a/b"), r"^a_b-[0-9a-f]{12}\.yaml$")
        self.assertNotEqual(script_filename("a/b_c"), script_filename("a_b/c"))

    def test_save_open(self):
        scripts = self.export(
            ("", "a/b"),
            ("", "a_b"),
            ("a", "b"),
            ("Network/Tools", "a/b"),
            ("", "/a"),
            ("", "../../a"),
        )

        files = Cache.get_files(f"{self.settings.CACHE_PATH}/scripts")
        self.assertEqual(len(files), len(scripts))

        for script in scripts:
            with self.subTest(script.unique_name):
                opened = Script.open(self.file(script), self.settings)
                self.assertEqual(opened.key, script.key)

    def test_same_unique_name(self):
        # Both scripts are called a/b when the menu path is included
        scripts = self.export(("", "a/b"), ("a", "b"))

        for script in scripts:
            with self.subTest(script.key):
                self.zabbix.reset_mock()
                file = self.file(script)

                self.assertEqual(
                    self.handler.import_file_changes([file], scripts), (["a/b"], [])
                )
                updated = self.zabbix.update_script.call_args.args[0]
                self.assertEqual(updated["scriptid"], script.scriptid)

                self.handler.delete_file_changes([file], [], scripts)
                self.zabbix.delete_scripts.assert_called_once_with([script.scriptid])


if __name__ == "__main__":
    unittest.main()
