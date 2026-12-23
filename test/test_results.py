import unittest
from unittest.mock import MagicMock, patch

from zabbixci import PullResult, PushResult
from zabbixci.handlers.synchronization.global_macro_synchronization import (
    GlobalMacroHandler,
)
from zabbixci.results import AssetResult
from zabbixci.settings import ApplicationSettings


class TestResults(unittest.TestCase):
    def test_pull(self):
        self.assertFalse(PullResult())
        self.assertFalse(PullResult(images=AssetResult(failed=["a"])))
        self.assertTrue(PullResult(images=AssetResult(deleted=["a"])))

        stats = PullResult(templates=AssetResult(["a", "b"], ["c"], [])).stats()
        self.assertEqual(stats["templates"], {"imported": 2, "deleted": 1, "failed": 0})

    def test_push(self):
        self.assertFalse(PushResult())
        self.assertTrue(PushResult(added=["a"]))
        self.assertEqual(
            PushResult(modified=["a"]).stats(),
            {"files": {"added": 0, "modified": 1, "deleted": 0}},
        )

    def test_failed_import_is_not_imported(self):
        settings = ApplicationSettings()
        settings.SYNC_GLOBAL_MACROS = True
        zabbix = MagicMock()
        handler = GlobalMacroHandler(zabbix, settings)
        macros = {}

        for name in ("{$GOOD}", "{$BAD}"):
            macros[name] = MagicMock(value="1", type=0)
            macros[name].name = name

        def create(macro):
            if macro["macro"] == "{$BAD}":
                raise ValueError("rejected")

        zabbix.create_global_macro.side_effect = create

        with (
            patch.object(handler, "read_validation", return_value=True),
            patch.object(handler, "object_validation", return_value=True),
            patch(
                "zabbixci.handlers.synchronization.global_macro_synchronization.GlobalMacro.open",
                side_effect=lambda file, _: macros[file],
            ),
            self.assertLogs("zabbixci", "ERROR"),
        ):
            result = handler.import_file_changes(["{$GOOD}", "{$BAD}"], [])

        self.assertEqual(result, (["{$GOOD}"], ["{$BAD}"]))
