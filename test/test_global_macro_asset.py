import os
import tempfile
import unittest

from zabbixci.assets.global_macro import SECRET_TYPE, GlobalMacro, macro_filename
from zabbixci.cache.cache import Cache
from zabbixci.handlers.validation.global_macro_validation import (
    GlobalMacroValidationHandler,
)
from zabbixci.settings import ApplicationSettings


class TestGlobalMacroAsset(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = ApplicationSettings()
        self.settings.CACHE_PATH = self.tmp.name
        Cache(self.settings.CACHE_PATH)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_whitelist_blocks_macros(self):
        handler = GlobalMacroValidationHandler(self.settings)

        for regex_matching in (False, True):
            with self.subTest(regex_matching=regex_matching):
                self.settings.REGEX_MATCHING = regex_matching
                self.assertTrue(handler.enforce_whitelist("{$SNMP_COMMUNITY}"))

    def test_filename_without_context(self):
        self.assertEqual(macro_filename("{$FOO_BAR}"), "FOO_BAR.yaml")
        self.assertEqual(macro_filename("{$FOO.BAR}"), "FOO.BAR.yaml")

    def test_filename_with_context(self):
        names = [
            "{$FOO_BAR}",
            "{$FOO:BAR}",
            '{$FOO:"BAR"}',
            '{$FOO:"bar baz"}',
            '{$FOO:"bar/baz"}',
            '{$FOO:regex:"^bar$"}',
        ]
        filenames = [macro_filename(name) for name in names]

        # Every macro gets its own file
        self.assertEqual(len(set(filenames)), len(names))

        for filename in filenames[1:]:
            self.assertRegex(filename, r"^FOO-[0-9a-f]{12}\.yaml$")

        # Filenames are stable
        self.assertEqual(macro_filename('{$FOO:"BAR"}'), filenames[2])

    def test_from_zabbix(self):
        macro = GlobalMacro.from_zabbix(
            {
                "globalmacroid": "5",
                "macro": "{$FOO}",
                "value": "bar",
                "description": "Description",
                "type": "0",
            },
            self.settings,
        )

        self.assertEqual(macro.global_macro_id, 5)
        self.assertEqual(macro.value, "bar")
        self.assertEqual(
            macro.export_dict,
            {
                "macro": "{$FOO}",
                "value": "bar",
                "description": "Description",
                "type": 0,
            },
        )

    def test_secret_from_zabbix(self):
        # Zabbix does not return the value of secret macros
        macro = GlobalMacro.from_zabbix(
            {
                "globalmacroid": "6",
                "macro": "{$SECRET}",
                "description": "",
                "type": str(SECRET_TYPE),
            },
            self.settings,
        )

        self.assertTrue(macro.is_secret)
        self.assertIsNone(macro.value)
        self.assertNotIn("value", macro.export_dict)

    def test_missing_attribute(self):
        with self.assertRaises(KeyError):
            GlobalMacro.from_zabbix({"globalmacroid": "7", "type": "0"}, self.settings)

    def test_save_open(self):
        for name, value, macro_type in [
            ('{$FOO:"bar"}', "value", 0),
            ("{$SECRET}", None, SECRET_TYPE),
        ]:
            macro = GlobalMacro(
                settings=self.settings,
                name=name,
                value=value,
                description="Description",
                type=macro_type,
            )
            macro.save()

            path = os.path.join(
                self.settings.CACHE_PATH,
                self.settings.GLOBAL_MACRO_PREFIX_PATH,
                macro.filename,
            )
            opened = GlobalMacro.open(path, self.settings)

            self.assertEqual(opened.name, name)
            self.assertEqual(opened.value, value)
            self.assertEqual(opened.description, "Description")
            self.assertEqual(opened.type, macro_type)


if __name__ == "__main__":
    unittest.main()
