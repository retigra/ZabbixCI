import unittest

from test.base_global_macro import SECRET_MACRO, BaseGlobalMacro


class TestGlobalMacro(BaseGlobalMacro, unittest.IsolatedAsyncioTestCase):
    async def test_secret_macro_ignored(self):
        # Secret macros are ignored when SYNC_SECRET_GLOBAL_MACROS is disabled
        macro = self.require_macro(SECRET_MACRO)

        self.zci._zabbix.update_global_macro(
            {"globalmacroid": macro["globalmacroid"], "description": "Changed"}
        )

        changed = await self.zci.push()
        self.assertFalse(changed, "Secret macro change detected while disabled")

        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        changed = await self.zci.push()
        self.assertFalse(changed, "Secret macro deletion detected while disabled")

        changed = await self.zci.pull()
        self.assertFalse(changed, "Secret macro restored while disabled")
        self.assertIsNone(self.get_macro(SECRET_MACRO), "Secret macro was imported")


if __name__ == "__main__":
    unittest.main()
