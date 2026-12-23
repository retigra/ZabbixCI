import os
import unittest
from unittest.mock import patch

from zabbixci.settings import ApplicationSettings
from zabbixci.zabbixci import ZabbixCI


class TestLogin(unittest.IsolatedAsyncioTestCase):
    async def test_login_ignores_environment(self):
        """
        zabbix_utils rejects a token when a user is set in the environment
        """
        settings = ApplicationSettings()
        settings.ZABBIX_TOKEN = "token"  # noqa: S105
        zabbixci = ZabbixCI(settings)
        environment = {"ZABBIX_USER": "main", "ZABBIX_PASSWORD": "main"}

        with (
            patch.dict(os.environ, environment),
            patch(
                "zabbix_utils.aioapi.AsyncZabbixAPI.send_sync_request",
                return_value={"result": "7.0.0"},
            ),
        ):
            await zabbixci.create_zabbix()
            await zabbixci._zabbix.zapi.client_session.close()
            self.assertEqual(os.environ["ZABBIX_USER"], "main")
