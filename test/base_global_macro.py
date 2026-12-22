import asyncio
import os
from os import getenv
from typing import Any

from ruamel.yaml import YAML

from test.base_test import BaseTest
from zabbixci import ZabbixCI
from zabbixci.assets.global_macro import SECRET_TYPE, macro_filename
from zabbixci.cache.cleanup import Cleanup

DEV_ZABBIX_URL = getenv("ZABBIX_URL", "http://localhost:8080")
DEV_ZABBIX_TOKEN = getenv("ZABBIX_TOKEN")
DEV_GIT_REMOTE = getenv("REMOTE", "")
CACHE_PATH = getenv("CACHE_PATH")

TEST_MACRO = "{$ZCI_TEST_MACRO}"
CONTEXT_MACRO = '{$ZCI_TEST_MACRO:"context"}'
SECRET_MACRO = "{$ZCI_TEST_SECRET}"  # noqa: S105

# Global macros created in Zabbix before every test, so the tests don't depend
# on the contents of the test branch
FIXTURES: list[dict[str, Any]] = [
    {
        "macro": TEST_MACRO,
        "value": "test_value",
        "description": "ZabbixCI test macro",
        "type": 0,
    },
    {
        "macro": CONTEXT_MACRO,
        "value": "context_value",
        "description": "ZabbixCI context test macro",
        "type": 0,
    },
    {
        "macro": SECRET_MACRO,
        "value": "secret_value",
        "description": "ZabbixCI secret test macro",
        "type": SECRET_TYPE,
    },
]


class BaseGlobalMacro(BaseTest):
    def setUp(self):
        self.prep()

        self.settings.ZABBIX_URL = DEV_ZABBIX_URL
        self.settings.ZABBIX_TOKEN = DEV_ZABBIX_TOKEN
        self.settings.REMOTE = DEV_GIT_REMOTE
        self.settings.SKIP_VERSION_CHECK = True
        self.settings.REGEX_MATCHING = False
        self.settings.SET_VERSION = True

        self.settings.SYNC_TEMPLATES = False
        self.settings.SYNC_ICONS = False
        self.settings.SYNC_BACKGROUNDS = False
        self.settings.SYNC_ICON_MAPS = False
        self.settings.SYNC_SCRIPTS = False
        self.settings.SYNC_GLOBAL_MACROS = True
        self.settings.SYNC_SECRET_GLOBAL_MACROS = False

        self.settings.GLOBAL_MACRO_BLACKLIST = ""
        self.settings.GLOBAL_MACRO_WHITELIST = ""

        self.zci = ZabbixCI(self.settings)

    def get_macro(self, name: str) -> dict | None:
        macros = self.zci._zabbix.get_global_macros([name])
        return macros[0] if macros else None

    def require_macro(self, name: str) -> dict:
        macro = self.get_macro(name)

        if not macro:
            self.fail(f"Global macro {name} not found in Zabbix")

        return macro

    def create_macro(self, name: str):
        fixture = next(f for f in FIXTURES if f["macro"] == name)
        self.zci._zabbix.create_global_macro(fixture)

    def macro_file(self, name: str) -> str:
        return os.path.join(
            self.settings.CACHE_PATH,
            self.settings.GLOBAL_MACRO_PREFIX_PATH,
            macro_filename(name),
        )

    def read_macro_file(self, name: str) -> dict:
        with open(self.macro_file(name), encoding="utf-8") as file:
            return YAML().load(file)

    def reset_fixtures(self):
        for fixture in FIXTURES:
            macro = self.get_macro(fixture["macro"])

            if macro:
                update = {k: v for k, v in fixture.items() if k != "macro"}
                self.zci._zabbix.update_global_macro(
                    {"globalmacroid": macro["globalmacroid"], **update}
                )
            else:
                self.zci._zabbix.create_global_macro(fixture)

    async def restore_state(self):
        self.zci._git.force_push(
            ["+refs/remotes/origin/test:refs/heads/main"],
            self.settings.REMOTE,
        )

        Cleanup.cleanup_cache(self.settings, full=True)
        self.zci.create_git()

        whitelist = self.settings.GLOBAL_MACRO_WHITELIST
        blacklist = self.settings.GLOBAL_MACRO_BLACKLIST
        sync_secrets = self.settings.SYNC_SECRET_GLOBAL_MACROS

        self.settings.GLOBAL_MACRO_WHITELIST = ""
        self.settings.GLOBAL_MACRO_BLACKLIST = ""

        # Restore the state of Zabbix, without touching the global macros, as
        # the test branch might not contain any
        self.settings.SYNC_GLOBAL_MACROS = False
        await self.zci.pull()
        self.settings.SYNC_GLOBAL_MACROS = True

        # Push the fixtures, so Git and Zabbix share the same starting point
        self.reset_fixtures()
        self.settings.SYNC_SECRET_GLOBAL_MACROS = True
        await self.zci.push()

        self.settings.GLOBAL_MACRO_WHITELIST = whitelist
        self.settings.GLOBAL_MACRO_BLACKLIST = blacklist
        self.settings.SYNC_SECRET_GLOBAL_MACROS = sync_secrets

    async def asyncSetUp(self):
        self.zci.create_git()
        await self.zci.create_zabbix()
        await self.restore_state()

    async def test_push_pull_remote_defaults(self):
        # Push default Zabbix global macros to remote
        await self.zci.push()

        # No changed when we have just pushed
        changed = await self.zci.pull()
        self.assertFalse(changed)

    async def test_global_macro_change(self):
        macro = self.require_macro(TEST_MACRO)

        # Update the macro
        self.zci._zabbix.update_global_macro(
            {"globalmacroid": macro["globalmacroid"], "value": "updated_value"}
        )

        # Push changes to git
        changed = await self.zci.push()
        self.assertTrue(changed, "Global macro change not detected")

        # Revert changes in Zabbix
        self.zci._zabbix.update_global_macro(
            {"globalmacroid": macro["globalmacroid"], "value": macro["value"]}
        )

        # Restore to Git version
        changed = await self.zci.pull()
        self.assertTrue(changed, "Global macro was not restored")

        # Assert Git version is imported back into Zabbix
        restored = self.require_macro(TEST_MACRO)
        self.assertEqual(restored["value"], "updated_value", "Value not restored")

    async def test_global_macro_delete(self):
        macro = self.require_macro(TEST_MACRO)

        # Deleted in Zabbix, restored from Git
        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        changed = await self.zci.pull()
        self.assertTrue(changed, "Global macro was not restored")
        self.assertIsNotNone(self.get_macro(TEST_MACRO), "Global macro not found")

        # Deleted in Zabbix, deletion pushed to Git
        macro = self.require_macro(TEST_MACRO)
        self.zci._zabbix.delete_global_macros([macro["globalmacroid"]])

        changed = await self.zci.push()
        self.assertTrue(changed, "Global macro deletion from Zabbix not detected")
        self.assertFalse(
            os.path.exists(self.macro_file(TEST_MACRO)),
            "Global macro file not removed",
        )

        # Recreated in Zabbix, deleted again because it is missing in Git
        self.create_macro(TEST_MACRO)

        changed = await self.zci.pull()
        self.assertTrue(changed, "Global macro deletion from Git was not detected")
        self.assertIsNone(self.get_macro(TEST_MACRO), "Global macro not deleted")

    async def test_global_macro_context(self):
        # Macros with and without context are stored in separate files
        self.assertTrue(os.path.exists(self.macro_file(TEST_MACRO)))
        self.assertTrue(os.path.exists(self.macro_file(CONTEXT_MACRO)))
        self.assertNotEqual(self.macro_file(TEST_MACRO), self.macro_file(CONTEXT_MACRO))

        macro = self.require_macro(CONTEXT_MACRO)

        self.zci._zabbix.update_global_macro(
            {"globalmacroid": macro["globalmacroid"], "value": "updated_context"}
        )

        changed = await self.zci.push()
        self.assertTrue(changed, "Context macro change not detected")

        # The macro without context is left untouched
        plain = self.require_macro(TEST_MACRO)
        self.assertEqual(plain["value"], "test_value")

        changed = await self.zci.pull()
        self.assertFalse(changed, "Unexpected changes after pushing context macro")

    async def asyncTearDown(self):
        await self.zci._zabbix.zapi.logout()

        # Close custom session, if it exists
        if self.zci._zabbix._client_session:
            await self.zci._zabbix._client_session.close()

        # Wait a couple of cycles for the session to close
        await asyncio.sleep(0.25)
