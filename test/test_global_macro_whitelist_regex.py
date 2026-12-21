import unittest

from test.base_global_macro import TEST_MACRO, BaseGlobalMacro


class TestGlobalMacroWhitelistRegex(BaseGlobalMacro, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.REGEX_MATCHING = True
        self.settings.GLOBAL_MACRO_WHITELIST = r"\{\$ZCI_TEST_.*\}"

    # Test global macro deletion with whitelist checks
    async def test_global_macro_delete(self):
        macro = self.require_macro(TEST_MACRO)
        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        self.settings.GLOBAL_MACRO_WHITELIST = (
            r"\{\$ZCI_TEST\}"  # Should not match partial names
        )

        changed = await self.zci.push()
        self.assertFalse(changed, "Global macro deletion detected outside of whitelist")

        self.settings.GLOBAL_MACRO_WHITELIST = r"\{\$ZCI_TEST_.*\}"

        changed = await self.zci.push()
        self.assertTrue(changed, "Global macro deletion not detected")


if __name__ == "__main__":
    unittest.main()
