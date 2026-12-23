import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from zabbix_utils import APIRequestError, ProcessingError

from zabbixci.handlers.synchronization import (
    global_macro_synchronization,
    icon_map_synchronization,
    image_synchronization,
    script_synchronization,
    template_synchronization,
)
from zabbixci.handlers.synchronization.deletion import delete_assets
from zabbixci.settings import ApplicationSettings

IDS = {"A": 1, "Used": 2, "B": 3}


def refuse_used(ids: list[int]):
    """
    Zabbix deletes all assets of a request, or none of them
    """
    if IDS["Used"] in ids:
        raise APIRequestError("Image is used in icon map")


class TestDeleteAssets(unittest.TestCase):
    def setUp(self):
        self.delete = MagicMock(side_effect=refuse_used)

    def requests(self) -> list[list[int]]:
        return [call.args[0] for call in self.delete.call_args_list]

    def test_single_request_when_accepted(self):
        self.assertEqual(delete_assets(self.delete, {1: "A", 3: "B"}, "image"), [])
        self.assertEqual(self.requests(), [[1, 3]])

    def test_refused_asset_does_not_block_others(self):
        with self.assertLogs("zabbixci", "ERROR") as logs:
            failed = delete_assets(self.delete, {1: "A", 2: "Used", 3: "B"}, "image")

        self.assertEqual(failed, [2])
        self.assertEqual(self.requests(), [[1, 2, 3], [1], [2], [3]])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("image Used: Image is used in icon map", logs.output[0])

    def test_single_asset_is_requested_once(self):
        with self.assertLogs("zabbixci", "ERROR"):
            self.assertEqual(delete_assets(self.delete, {2: "Used"}, "image"), [2])

        self.assertEqual(self.requests(), [[2]])

    def test_nothing_to_delete(self):
        self.assertEqual(delete_assets(self.delete, {}, "image"), [])
        self.delete.assert_not_called()

    def test_connection_error_is_raised(self):
        self.delete.side_effect = ProcessingError("Unable to connect")

        with self.assertRaises(ProcessingError):
            delete_assets(self.delete, {1: "A", 3: "B"}, "image")

        self.delete.assert_called_once()


class TestRefusedDeletion(unittest.TestCase):
    """
    Every handler reports the refused asset as failed, and deletes the other assets
    """

    def setUp(self):
        self.settings = ApplicationSettings()
        self.settings.SYNC_ICONS = True
        self.settings.SYNC_ICON_MAPS = True
        self.settings.SYNC_SCRIPTS = True
        self.settings.SYNC_GLOBAL_MACROS = True
        self.settings.CREATE_TEMPLATE_GROUPS = False
        self.zabbix = MagicMock()

    def check(self, handler_class, asset_class, open_method, delete_method, *args):
        delete = getattr(self.zabbix, delete_method)
        delete.side_effect = refuse_used
        handler = handler_class(self.zabbix, self.settings)

        with (
            patch.object(handler, "read_validation", return_value=True),
            patch.object(handler, "object_validation", return_value=True),
            # The deleted files are asset names, their contents are not read
            patch.object(
                asset_class,
                open_method,
                side_effect=lambda file, _settings: SimpleNamespace(
                    name=file,
                    unique_name=file,
                    key=("", file),
                    uuid=file,
                    is_template=True,
                ),
            ),
        ):
            with self.assertLogs("zabbixci", "ERROR"):
                result = handler.delete_file_changes(list(IDS), *args)

            self.assertEqual(result, (["A", "B"], ["Used"]))

            self.settings.DRY_RUN = True
            delete.reset_mock()
            result = handler.delete_file_changes(list(IDS), *args)
            self.assertEqual(result, (list(IDS), []))
            delete.assert_not_called()

    def objects(self, id_attribute: str) -> list[SimpleNamespace]:
        return [
            SimpleNamespace(
                name=name,
                unique_name=name,
                key=("", name),
                **{id_attribute: asset_id},
            )
            for name, asset_id in IDS.items()
        ]

    def test_images(self):
        self.check(
            image_synchronization.ImageHandler,
            image_synchronization.Image,
            "open",
            "delete_images",
            [],
            self.objects("image_id"),
        )

    def test_icon_maps(self):
        self.check(
            icon_map_synchronization.IconMapHandler,
            icon_map_synchronization.IconMap,
            "partial_open",
            "delete_icon_maps",
            [],
            self.objects("icon_mapid"),
        )

    def test_scripts(self):
        self.check(
            script_synchronization.ScriptHandler,
            script_synchronization.Script,
            "open",
            "delete_scripts",
            [],
            self.objects("scriptid"),
        )

    def test_global_macros(self):
        self.check(
            global_macro_synchronization.GlobalMacroHandler,
            global_macro_synchronization.GlobalMacro,
            "open",
            "delete_global_macros",
            [],
            self.objects("global_macro_id"),
        )

    def test_templates(self):
        self.check(
            template_synchronization.TemplateHandler,
            template_synchronization.Template,
            "open",
            "delete_templates",
            [
                {"templateid": asset_id, "uuid": name, "hosts": "0", "templates": []}
                for name, asset_id in IDS.items()
            ],
        )


if __name__ == "__main__":
    unittest.main()
