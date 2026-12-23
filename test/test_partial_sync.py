import tempfile
import unittest
from os import path
from unittest.mock import MagicMock

from zabbixci.assets.script import Script
from zabbixci.cache.cache import Cache
from zabbixci.cache.cleanup import Cleanup
from zabbixci.cli import read_args
from zabbixci.handlers.synchronization.icon_map_synchronization import IconMapHandler
from zabbixci.handlers.synchronization.script_synchronization import ScriptHandler
from zabbixci.settings import ApplicationSettings

SCRIPTS = [
    {"scriptid": "1", "name": "Ping", "menu_path": "", "usrgrpid": ""},
    {"scriptid": "2", "name": "Ping", "menu_path": "Network/Tools", "usrgrpid": ""},
    {"scriptid": "3", "name": "Traceroute", "menu_path": "Network", "usrgrpid": ""},
]


class TestPartialSync(unittest.TestCase):
    """
    Assets that are not synchronized must be left as they are
    """

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.settings = ApplicationSettings()
        self.settings.CACHE_PATH = path.join(directory.name, "cache")

        # Cache is a singleton, restore its path for the other tests
        previous = getattr(getattr(Cache, "_instance", None), "_cache_dir", None)
        if previous:
            self.addCleanup(Cache, previous)
        Cache(self.settings.CACHE_PATH)

    def create_icon_map(self) -> str:
        directory = f"{self.settings.CACHE_PATH}/icon-maps"
        Cache.makedirs(directory)
        file = f"{directory}/Cloud.yaml"

        with Cache.open(file, "w") as stream:
            stream.write("name: Cloud\ndefault_icon_name: Cloud_(24)\nmappings: []\n")

        return file

    def test_script_whitelist_menu_path(self):
        self.settings.SYNC_SCRIPTS = True
        zabbix = MagicMock()

        # Filter on name like the Zabbix API does
        zabbix.get_scripts.side_effect = lambda search=None: [
            script for script in SCRIPTS if not search or script["name"] in search
        ]

        for whitelist, expected in {
            "": ["Ping", "Network/Tools/Ping", "Network/Traceroute"],
            "Ping": ["Ping"],
            "Network/Tools/Ping": ["Network/Tools/Ping"],
            "Ping,Network/Traceroute": ["Ping", "Network/Traceroute"],
        }.items():
            with self.subTest(whitelist):
                self.settings.SCRIPT_WHITELIST = whitelist
                scripts = ScriptHandler(zabbix, self.settings).script_to_cache()

                self.assertEqual([s.unique_name for s in scripts], expected)

                for script in scripts:
                    file = f"{self.settings.CACHE_PATH}/scripts/{script.unique_name}"
                    saved = Script.open(f"{file}.yaml", self.settings)
                    self.assertEqual(saved.unique_name, script.unique_name)

    def test_icon_maps_without_icons(self):
        self.settings.SYNC_ICON_MAPS = True
        self.settings.SYNC_ICONS = False
        file = self.create_icon_map()
        zabbix = MagicMock()
        handler = IconMapHandler(zabbix, self.settings)

        Cleanup.cleanup_cache(self.settings)
        self.assertTrue(path.exists(file))

        self.assertEqual(handler.icon_map_to_cache([]), [])
        self.assertEqual(handler.import_file_changes([file], [], []), ([], []))
        self.assertEqual(handler.delete_file_changes([file], [], []), ([], []))
        self.assertEqual(zabbix.mock_calls, [])

    def test_icon_maps_with_icons(self):
        self.settings.SYNC_ICON_MAPS = True
        self.settings.SYNC_ICONS = True
        file = self.create_icon_map()

        Cleanup.cleanup_cache(self.settings)
        self.assertFalse(path.exists(file))


class TestBatchSize(unittest.TestCase):
    def test_batch_size(self):
        self.assertEqual(read_args(["push", "--batch-size", "10"]).batch_size, 10)
