import unittest
from os import getenv

from test.base_scripts import BaseScripts

DEV_ZABBIX_URL = getenv("ZABBIX_URL")
DEV_ZABBIX_TOKEN = getenv("ZABBIX_TOKEN")
DEV_GIT_REMOTE = getenv("REMOTE")


class TestScriptsWhitelist(BaseScripts, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.SCRIPT_WHITELIST = (
            "Traceroute,Ping,Detect operating system,Detect operating system (renamed)"
        )

    # Test script deletion with whitelist checks
    async def test_script_delete(self):
        # Delete a script
        script_id = self.zci._zabbix.get_scripts(["Traceroute"])[0]["scriptid"]
        self.zci._zabbix.delete_scripts([script_id])

        self.settings.SCRIPT_WHITELIST = "Nonexistent script"

        # Push changes to git
        changed = await self.zci.push()
        self.assertFalse(changed, "Script deletion detected outside of whitelist")

        self.settings.SCRIPT_WHITELIST = (
            "Traceroute,Ping,Detect operating system,Detect operating system (renamed)"
        )
        self.settings.SYNC_SCRIPTS = False
        changed = await self.zci.push()
        self.assertFalse(changed, "Script deletion detected when sync is disabled")

        self.settings.SYNC_SCRIPTS = True


if __name__ == "__main__":
    unittest.main()
