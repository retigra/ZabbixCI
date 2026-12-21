import unittest

from test.base_global_macro import SECRET_MACRO, BaseGlobalMacro
from zabbixci.assets.global_macro import SECRET_TYPE


class TestGlobalMacroSecret(BaseGlobalMacro, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.SYNC_SECRET_GLOBAL_MACROS = True

    async def test_secret_macro_export(self):
        # Secret macros are exported without their value
        data = self.read_macro_file(SECRET_MACRO)

        self.assertEqual(data["macro"], SECRET_MACRO)
        self.assertEqual(int(data["type"]), SECRET_TYPE)
        self.assertNotIn("value", data, "Secret value was exported")

    async def test_secret_macro_change(self):
        macro = self.require_macro(SECRET_MACRO)

        self.zci._zabbix.update_global_macro(
            {"globalmacroid": macro["globalmacroid"], "description": "Changed"}
        )

        changed = await self.zci.push()
        self.assertTrue(changed, "Secret macro change not detected")

        # Revert changes in Zabbix
        self.zci._zabbix.update_global_macro(
            {
                "globalmacroid": macro["globalmacroid"],
                "description": macro["description"],
            }
        )

        changed = await self.zci.pull()
        self.assertTrue(changed, "Secret macro was not restored")

        restored = self.require_macro(SECRET_MACRO)
        self.assertEqual(restored["description"], "Changed")
        self.assertEqual(int(restored["type"]), SECRET_TYPE)

    async def test_secret_macro_restore(self):
        # A deleted secret macro is recreated without a value
        macro = self.require_macro(SECRET_MACRO)

        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        changed = await self.zci.pull()
        self.assertTrue(changed, "Secret macro was not restored")

        restored = self.require_macro(SECRET_MACRO)
        self.assertEqual(int(restored["type"]), SECRET_TYPE)


if __name__ == "__main__":
    unittest.main()
