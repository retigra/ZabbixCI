import unittest

from test.base_global_macro import TEST_MACRO, BaseGlobalMacro


class TestGlobalMacroBlacklistRegex(BaseGlobalMacro, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.REGEX_MATCHING = True
        self.settings.GLOBAL_MACRO_BLACKLIST = r"\{\$ZCI_NONEXISTENT_.*\}"

    # Test global macro deletion with blacklist checks
    async def test_global_macro_delete(self):
        macro = self.require_macro(TEST_MACRO)
        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        self.settings.GLOBAL_MACRO_BLACKLIST = r"\{\$ZCI_TEST_MACRO.*\}"

        changed = await self.zci.push()
        self.assertFalse(changed, "Global macro deletion detected inside of blacklist")

        self.settings.GLOBAL_MACRO_BLACKLIST = r"\{\$ZCI_NONEXISTENT_.*\}"

        changed = await self.zci.push()
        self.assertTrue(changed, "Global macro deletion not detected")


if __name__ == "__main__":
    unittest.main()
