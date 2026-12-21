import unittest
from os import getenv

from test.base_scripts import BaseScripts

DEV_ZABBIX_URL = getenv("ZABBIX_URL")
DEV_ZABBIX_TOKEN = getenv("ZABBIX_TOKEN")
DEV_GIT_REMOTE = getenv("REMOTE")


class TestScriptsBlacklist(BaseScripts, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.SCRIPT_BLACKLIST = "Not existing script,Not existing script 2"

    # Test script deletion with whitelist checks
    async def test_script_delete(self):
        # Delete a script
        script_id = self.zci._zabbix.get_scripts(["Traceroute"])[0]["scriptid"]
        self.zci._zabbix.delete_scripts([script_id])

        self.settings.SCRIPT_BLACKLIST = "Traceroute"

        # Push changes to git
        changed = await self.zci.push()
        self.assertFalse(changed, "Script deletion detected inside of blacklist")

        self.settings.SCRIPT_BLACKLIST = "Not existing script,Not existing script 2"


if __name__ == "__main__":
    unittest.main()
