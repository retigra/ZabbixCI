import unittest

from test.base_global_macro import CONTEXT_MACRO, TEST_MACRO, BaseGlobalMacro


class TestGlobalMacroWhitelist(BaseGlobalMacro, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.GLOBAL_MACRO_WHITELIST = f"{TEST_MACRO},{CONTEXT_MACRO}"

    # Test global macro deletion with whitelist checks
    async def test_global_macro_delete(self):
        macro = self.require_macro(TEST_MACRO)
        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        self.settings.GLOBAL_MACRO_WHITELIST = "{$ZCI_NONEXISTENT}"

        changed = await self.zci.push()
        self.assertFalse(changed, "Global macro deletion detected outside of whitelist")

        self.settings.GLOBAL_MACRO_WHITELIST = f"{TEST_MACRO},{CONTEXT_MACRO}"

        changed = await self.zci.push()
        self.assertTrue(changed, "Global macro deletion not detected")


if __name__ == "__main__":
    unittest.main()
