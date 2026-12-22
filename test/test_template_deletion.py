import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from zabbixci.handlers.synchronization import template_synchronization
from zabbixci.handlers.synchronization.template_synchronization import TemplateHandler
from zabbixci.settings import ApplicationSettings, ZabbixCISettings


def zabbix_template(name: str, hosts: int = 0, used_by: tuple[str, ...] = ()) -> dict:
    """
    A template object as returned by Zabbix `template.get` in `get_templates`,
    using the name as UUID to keep the fixtures readable
    """
    return {
        "templateid": f"id-{name}",
        "uuid": name,
        "host": name,
        "hosts": str(hosts),
        "templates": [{"uuid": user, "host": user} for user in used_by],
    }


def by_uuid(*templates: dict) -> dict[str, dict]:
    return {t["uuid"]: t for t in templates}


# Templates in the ZabbixCI scope, "Outside" is a template that is not part of it
TEMPLATE_OBJECTS = [
    # Used by hosts through an in-scope template
    zabbix_template("Hosts", used_by=("Hosts user",)),
    zabbix_template("Hosts user", hosts=2),
    # Used by a template outside the scope, without any hosts in scope
    zabbix_template("Scope", used_by=("Outside",)),
    # Used by hosts in scope and by a template outside the scope
    zabbix_template("Both", used_by=("Both user", "Outside")),
    zabbix_template("Both user", hosts=1),
    # Used by an in-scope template, without any hosts
    zabbix_template("Free", used_by=("Free user",)),
    zabbix_template("Free user"),
]

DELETED_FILES = ["Hosts", "Scope", "Both", "Free"]


class TestTemplateUsage(unittest.TestCase):
    def test_direct_hosts(self):
        objects = by_uuid(zabbix_template("A", hosts=3))

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (3, []))

    def test_unused(self):
        objects = by_uuid(zabbix_template("A"))

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (0, []))

    def test_hosts_through_template_chain(self):
        # A is used by B, B is used by C, hosts are linked at every level
        objects = by_uuid(
            zabbix_template("A", hosts=1, used_by=("B",)),
            zabbix_template("B", hosts=2, used_by=("C",)),
            zabbix_template("C", hosts=4),
        )

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (7, []))

    def test_shared_template_counted_once(self):
        # A is used by B and C, which are both used by D
        objects = by_uuid(
            zabbix_template("A", used_by=("B", "C")),
            zabbix_template("B", used_by=("D",)),
            zabbix_template("C", used_by=("D",)),
            zabbix_template("D", hosts=3),
        )

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (3, []))

    def test_out_of_scope_direct(self):
        objects = by_uuid(zabbix_template("A", used_by=("Outside",)))

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (0, ["Outside"]))

    def test_out_of_scope_through_template_chain(self):
        # A is used by B, B is used by a template outside the scope
        objects = by_uuid(
            zabbix_template("A", used_by=("B",)),
            zabbix_template("B", hosts=1, used_by=("Outside",)),
        )

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (1, ["Outside"]))

    def test_out_of_scope_reported_once(self):
        objects = by_uuid(
            zabbix_template("A", used_by=("B", "C")),
            zabbix_template("B", used_by=("Outside",)),
            zabbix_template("C", used_by=("Outside",)),
        )

        self.assertEqual(TemplateHandler.template_usage(objects, "A"), (0, ["Outside"]))


class TestTemplateDeletion(unittest.TestCase):
    def setUp(self):
        self.settings = ApplicationSettings()
        self.settings.CREATE_TEMPLATE_GROUPS = False

        self.zabbix = MagicMock()
        self.handler = TemplateHandler(self.zabbix, self.settings)

        # The deleted files are template names, their contents are not read
        patches = [
            patch.object(TemplateHandler, "read_validation", return_value=True),
            patch.object(TemplateHandler, "object_validation", return_value=True),
            patch.object(
                template_synchronization.Template,
                "open",
                side_effect=lambda file, _settings: SimpleNamespace(
                    name=file, uuid=file, is_template=True
                ),
            ),
        ]

        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def delete(self, deleted_files=None, template_objects=None) -> list[str]:
        return self.handler.delete_file_changes(
            DELETED_FILES if deleted_files is None else deleted_files,
            [],
            TEMPLATE_OBJECTS if template_objects is None else template_objects,
        )

    def deleted_ids(self) -> list[str]:
        if not self.zabbix.delete_templates.called:
            return []

        return self.zabbix.delete_templates.call_args.args[0]

    def test_setting_combinations(self):
        expected = {
            # (LINKED_TEMPLATE_DELETION, OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION): deleted
            (False, False): ["Free"],
            (False, True): ["Scope", "Free"],
            (True, False): ["Hosts", "Free"],
            (True, True): ["Hosts", "Scope", "Both", "Free"],
        }

        for (linked, out_of_scope), deleted in expected.items():
            with self.subTest(linked=linked, out_of_scope=out_of_scope):
                self.zabbix.reset_mock()
                self.settings.LINKED_TEMPLATE_DELETION = linked
                self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION = out_of_scope

                self.assertEqual(self.delete(), deleted)
                self.assertEqual(self.deleted_ids(), [f"id-{name}" for name in deleted])

    def test_defaults_are_safe(self):
        self.assertFalse(self.settings.LINKED_TEMPLATE_DELETION)
        self.assertFalse(self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION)

        self.assertEqual(self.delete(), ["Free"])

    def test_skips_usage_lookup_when_both_enabled(self):
        self.settings.LINKED_TEMPLATE_DELETION = True
        self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION = True

        with patch.object(TemplateHandler, "template_usage") as template_usage:
            self.delete()

        template_usage.assert_not_called()

    def test_template_not_in_zabbix(self):
        self.assertEqual(self.delete(["Missing", "Free"]), ["Free"])
        self.assertEqual(self.deleted_ids(), ["id-Free"])

    def test_nothing_to_delete(self):
        self.assertEqual(self.delete(["Hosts", "Scope"]), [])
        self.zabbix.delete_templates.assert_not_called()

    def test_dry_run(self):
        self.settings.DRY_RUN = True

        self.assertEqual(self.delete(), ["Free"])
        self.zabbix.delete_templates.assert_not_called()

    def test_sync_templates_disabled(self):
        self.settings.SYNC_TEMPLATES = False

        self.assertEqual(self.delete(), [])
        self.zabbix.delete_templates.assert_not_called()

    def test_imported_template_not_deleted(self):
        # A template that is imported under a different name or path is kept
        deleted = self.handler.delete_file_changes(
            ["Free", "Scope"], ["Free"], TEMPLATE_OBJECTS
        )

        self.assertEqual(deleted, [])
        self.zabbix.delete_templates.assert_not_called()


class TestTemplateDeletionSettings(unittest.TestCase):
    KEYS = ("LINKED_TEMPLATE_DELETION", "OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION")

    def test_from_env(self):
        for key in self.KEYS:
            for value, expected in [("true", True), ("TRUE", True), ("false", False)]:
                with self.subTest(key=key, value=value):
                    with patch.dict(os.environ, {key: value}):
                        settings = ZabbixCISettings()
                        settings.from_env()

                    self.assertIs(getattr(settings, key), expected)

    def test_from_config(self):
        for key in self.KEYS:
            with self.subTest(key=key):
                with tempfile.TemporaryDirectory() as directory:
                    config = os.path.join(directory, "config.yaml")

                    with open(config, "w", encoding="utf-8") as f:
                        f.write(f"{key.lower()}: true\n")

                    settings = ZabbixCISettings()
                    settings.read_config(config)

                self.assertIs(getattr(settings, key), True)


if __name__ == "__main__":
    unittest.main()
