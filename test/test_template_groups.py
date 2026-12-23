import unittest

from test.base_templates import BaseTemplateSetup
from zabbixci.zabbix.zabbix import ZabbixConstants

# Fixtures created by the tests, removed before and after every test
TEMPLATE = "ZabbixCI template groups"
PARENT_GROUP = "ZabbixCI template groups"
NESTED_ROOT = f"{PARENT_GROUP}/Team"
SUB_GROUP = f"{NESTED_ROOT}/Sub"
OUTSIDE_PARENT_GROUP = "ZabbixCI template groups outside root"
OUTSIDE_GROUP = f"{OUTSIDE_PARENT_GROUP}/Sub"

ALL_GROUPS = [
    PARENT_GROUP,
    NESTED_ROOT,
    SUB_GROUP,
    OUTSIDE_PARENT_GROUP,
    OUTSIDE_GROUP,
]


class TestTemplateGroups(BaseTemplateSetup, unittest.IsolatedAsyncioTestCase):
    """
    Import of templates while their groups are missing or already exist,
    see CREATE_TEMPLATE_GROUPS
    """

    async def asyncSetUp(self):
        self.zci.create_git()
        await self.zci.create_zabbix()
        self.remove_fixtures()
        await self.restore_state()

        self.settings.ROOT_TEMPLATE_GROUP = NESTED_ROOT

    async def asyncTearDown(self):
        try:
            self.remove_fixtures()
        finally:
            await super().asyncTearDown()

    def fixture_groups(self) -> dict[str, str]:
        """
        Group ids of the existing fixture groups, by name
        """
        groups = self.zci._zabbix.get_template_group(
            [PARENT_GROUP, OUTSIDE_PARENT_GROUP]
        )
        return {group["name"]: group["groupid"] for group in groups}

    def template_exists(self) -> bool:
        return bool(self.zci._zabbix.get_templates_name([TEMPLATE]))

    def remove_template(self):
        templates = self.zci._zabbix.get_templates_name([TEMPLATE])

        if templates:
            self.zci._zabbix.delete_templates([t["templateid"] for t in templates])

    def remove_groups(self):
        groups = self.fixture_groups()
        # Before Zabbix 6.2, templates are placed in host groups
        separate = (
            self.zci._zabbix.api_version
            >= ZabbixConstants.TEMPLATE_GROUP_API_VERSION_THRESHOLD
        )

        if groups:
            self.zci._zabbix._delete(
                "templategroup.delete" if separate else "hostgroup.delete",
                list(groups.values()),
            )

    def remove_fixtures(self):
        self.remove_template()
        self.remove_groups()

    async def push_template(self, *template_groups: str):
        """
        Push a template in the given groups to Git, and remove it from Zabbix
        """
        for name in ALL_GROUPS:
            self.zci._zabbix.create_template_group(name)

        groups = self.fixture_groups()
        self.zci._zabbix.zapi.send_sync_request(
            "template.create",
            {
                "host": TEMPLATE,
                "groups": [{"groupid": groups[name]} for name in template_groups],
            },
        )

        self.assertTrue(await self.zci.push(), "Template was not pushed")
        self.remove_template()

    async def assert_import(self):
        result = await self.zci.pull()
        self.assertEqual(result.templates.failed, [])
        self.assertEqual(len(result.templates.imported), 1)
        self.assertTrue(self.template_exists(), "Template was not imported")

    async def test_nested_root_group_exists(self):
        await self.push_template(SUB_GROUP)
        await self.assert_import()

    async def test_group_outside_root_exists(self):
        await self.push_template(NESTED_ROOT, OUTSIDE_GROUP)
        await self.assert_import()

    async def test_missing_groups_are_created(self):
        await self.push_template(SUB_GROUP, OUTSIDE_GROUP)
        self.remove_groups()

        await self.assert_import()
        self.assertEqual(set(self.fixture_groups()), set(ALL_GROUPS))

    async def test_only_parent_group_exists(self):
        await self.push_template(SUB_GROUP)
        self.remove_groups()
        self.zci._zabbix.create_template_group(PARENT_GROUP)

        await self.assert_import()
        self.assertEqual(
            set(self.fixture_groups()), {PARENT_GROUP, NESTED_ROOT, SUB_GROUP}
        )
