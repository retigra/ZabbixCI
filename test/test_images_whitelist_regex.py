import unittest
from os import getenv

from test.base_images import BaseImages

DEV_ZABBIX_URL = getenv("ZABBIX_URL")
DEV_ZABBIX_TOKEN = getenv("ZABBIX_TOKEN")
DEV_GIT_REMOTE = getenv("REMOTE")


class TestImageWhitelistRegex(BaseImages, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.settings.REGEX_MATCHING = True
        self.settings.IMAGE_WHITELIST = "Cloud_.*"
