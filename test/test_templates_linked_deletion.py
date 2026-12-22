import unittest

from test.base_templates import BaseTemplateSetup
from zabbixci.zabbix.zabbix import ZabbixConstants

# Seeded template that is removed from Git while it is still in use in Zabbix
TEMPLATE = "Acronis Cyber Protect Cloud by HTTP"

# Fixtures created by the tests, removed before and after every test
HOST = "ZabbixCI linked deletion host"
HOST_GROUP = "ZabbixCI linked deletion hosts"
USER_TEMPLATE = "ZabbixCI linked deletion user"
OUT_OF_SCOPE_TEMPLATE = "ZabbixCI linked deletion out of scope"
# Not part of the root template group, so outside the ZabbixCI scope
OUT_OF_SCOPE_GROUP = "ZabbixCI linked deletion out of scope"


class TestTemplatesLinkedDeletion(BaseTemplateSetup, unittest.IsolatedAsyncioTestCase):
    """
    Deletion of templates removed from Git that are still in use in Zabbix,
    see LINKED_TEMPLATE_DELETION and OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION
    """

    async def asyncSetUp(self):
        self.zci.create_git()
        await self.zci.create_zabbix()

        # Fixtures left behind by an interrupted run would block restoring the state
        self.remove_fixtures()
        await self.restore_state()

    async def asyncTearDown(self):
        try:
            self.remove_fixtures()
        finally:
            await super().asyncTearDown()

    def call(self, method: str, params: dict):
        return self.zci._zabbix.zapi.send_sync_request(method, params)["result"]

    @property
    def separate_template_groups(self) -> bool:
        # Before Zabbix 6.2, templates are placed in host groups
        return (
            self.zci._zabbix.api_version
            >= ZabbixConstants.TEMPLATE_GROUP_API_VERSION_THRESHOLD
        )

    def template_id(self, name: str) -> str:
        return self.zci._zabbix.get_templates_name([name])[0]["templateid"]

    def template_exists(self, name: str) -> bool:
        return bool(self.zci._zabbix.get_templates_name([name]))

    def template_group_id(self, name: str) -> str:
        groups = self.zci._zabbix.get_template_group([name])
        return next(g["groupid"] for g in groups if g["name"] == name)

    def create_host(self, template_name: str):
        groups = self.call("hostgroup.get", {"filter": {"name": [HOST_GROUP]}})
        groupid = (
            groups[0]["groupid"]
            if groups
            else self.call("hostgroup.create", {"name": HOST_GROUP})["groupids"][0]
        )

        self.call(
            "host.create",
            {
                "host": HOST,
                "groups": [{"groupid": groupid}],
                "templates": [{"templateid": self.template_id(template_name)}],
            },
        )

    def create_template(self, name: str, groupid: str, linked_template: str):
        self.call(
            "template.create",
            {
                "host": name,
                "groups": [{"groupid": groupid}],
                "templates": [{"templateid": self.template_id(linked_template)}],
            },
        )

    def remove_fixtures(self):
        hosts = self.call(
            "host.get", {"output": ["hostid"], "filter": {"host": [HOST]}}
        )
        if hosts:
            self.zci._zabbix._delete("host.delete", [h["hostid"] for h in hosts])

        templates = self.zci._zabbix.get_templates_name(
            [USER_TEMPLATE, OUT_OF_SCOPE_TEMPLATE]
        )
        if templates:
            self.zci._zabbix.delete_templates([t["templateid"] for t in templates])

        host_groups = [HOST_GROUP]

        if self.separate_template_groups:
            template_groups = self.call(
                "templategroup.get",
                {"output": ["groupid"], "filter": {"name": [OUT_OF_SCOPE_GROUP]}},
            )
            if template_groups:
                self.zci._zabbix._delete(
                    "templategroup.delete", [g["groupid"] for g in template_groups]
                )
        else:
            host_groups.append(OUT_OF_SCOPE_GROUP)

        groups = self.call(
            "hostgroup.get", {"output": ["groupid"], "filter": {"name": host_groups}}
        )
        if groups:
            self.zci._zabbix._delete("hostgroup.delete", [g["groupid"] for g in groups])

    async def remove_template_from_git(self):
        """
        Remove TEMPLATE from the main branch, while it stays in Zabbix
        """
        self.zci._zabbix.delete_templates([self.template_id(TEMPLATE)])

        changed = await self.zci.push()
        self.assertTrue(changed, "Deletion from Zabbix not detected")

        self.settings.PULL_BRANCH = "test"
        changed = await self.zci.pull()
        self.assertTrue(changed, "Template was not restored")

        self.settings.PULL_BRANCH = "main"
        self.assertTrue(self.template_exists(TEMPLATE), "Template not restored")

    async def test_linked_host_blocks_deletion(self):
        await self.remove_template_from_git()
        self.create_host(TEMPLATE)

        await self.zci.pull()
        self.assertTrue(
            self.template_exists(TEMPLATE), "Template with linked host was deleted"
        )

        # The scope check does not allow deletion of templates with hosts
        self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION = True
        await self.zci.pull()
        self.assertTrue(
            self.template_exists(TEMPLATE),
            "Template with linked host was deleted by OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION",
        )

        self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION = False
        self.settings.LINKED_TEMPLATE_DELETION = True
        changed = await self.zci.pull()
        self.assertTrue(changed, "Template deletion from Git was not detected")
        self.assertFalse(
            self.template_exists(TEMPLATE),
            "Template not deleted with LINKED_TEMPLATE_DELETION enabled",
        )

    async def test_linked_host_through_template_blocks_deletion(self):
        await self.remove_template_from_git()

        # USER_TEMPLATE is in scope, but not in Git, so it is removed on pull as well
        self.create_template(
            USER_TEMPLATE,
            self.template_group_id(self.settings.ROOT_TEMPLATE_GROUP),
            TEMPLATE,
        )
        self.create_host(USER_TEMPLATE)

        await self.zci.pull()
        self.assertTrue(
            self.template_exists(TEMPLATE),
            "Template used by a host through another template was deleted",
        )
        self.assertTrue(
            self.template_exists(USER_TEMPLATE),
            "Template with linked host was deleted",
        )

        self.settings.LINKED_TEMPLATE_DELETION = True
        changed = await self.zci.pull()
        self.assertTrue(changed, "Template deletion from Git was not detected")
        self.assertFalse(
            self.template_exists(TEMPLATE),
            "Template not deleted with LINKED_TEMPLATE_DELETION enabled",
        )
        self.assertFalse(
            self.template_exists(USER_TEMPLATE),
            "Template not deleted with LINKED_TEMPLATE_DELETION enabled",
        )

    async def test_out_of_scope_template_blocks_deletion(self):
        await self.remove_template_from_git()

        group_id = self.zci._zabbix.create_template_group(OUT_OF_SCOPE_GROUP)[
            "groupids"
        ][0]
        self.create_template(OUT_OF_SCOPE_TEMPLATE, group_id, TEMPLATE)

        await self.zci.pull()
        self.assertTrue(
            self.template_exists(TEMPLATE),
            "Template used by a template outside the scope was deleted",
        )

        # The host check does not allow deletion of templates used outside the scope
        self.settings.LINKED_TEMPLATE_DELETION = True
        await self.zci.pull()
        self.assertTrue(
            self.template_exists(TEMPLATE),
            "Template used by a template outside the scope was deleted by LINKED_TEMPLATE_DELETION",
        )

        self.settings.LINKED_TEMPLATE_DELETION = False
        self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION = True
        changed = await self.zci.pull()
        self.assertTrue(changed, "Template deletion from Git was not detected")
        self.assertFalse(
            self.template_exists(TEMPLATE),
            "Template not deleted with OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION enabled",
        )
        self.assertTrue(
            self.template_exists(OUT_OF_SCOPE_TEMPLATE),
            "Template outside the scope was deleted",
        )


if __name__ == "__main__":
    unittest.main()
