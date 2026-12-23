import asyncio
import logging
from http import HTTPStatus
from io import StringIO

from aiohttp import ClientError, ClientResponseError
from ruamel.yaml import YAML
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)
from zabbix_utils import APIRequestError, ProcessingError

from zabbixci.assets.template import Template
from zabbixci.exceptions import ZabbixError
from zabbixci.handlers.synchronization.deletion import delete_assets
from zabbixci.handlers.validation.template_validation import TemplateValidationHandler
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbix.zabbix import Zabbix

logger = logging.getLogger(__name__)
yaml = YAML()

EXPORT_ATTEMPTS = 5
EXPORT_WAIT = wait_exponential(max=10)


def is_temporary_error(error: BaseException) -> bool:
    """
    Check if a failed export can succeed when it is tried again. Errors returned by the
    Zabbix API are permanent, zabbix_utils also closes the session after them.
    """
    if isinstance(error, ClientResponseError):
        return (
            error.status == HTTPStatus.TOO_MANY_REQUESTS
            or error.status >= HTTPStatus.INTERNAL_SERVER_ERROR
        )

    return isinstance(error, (ClientError, TimeoutError))


class TemplateHandler(TemplateValidationHandler):
    """
    Handler for importing templates into Zabbix based on changed files. Includes validation steps based on self.settings.

    :param zabbix: Zabbix instance
    """

    _zabbix: Zabbix
    _existing_template_groups: list[str]
    # UUIDs of the changed templates in Git, imported or not
    _git_template_ids: set[str]

    def __init__(self, zabbix: Zabbix, settings: ApplicationSettings):
        super().__init__(settings)

        self._zabbix = zabbix
        self._git_template_ids = set()

        if self.settings.CREATE_TEMPLATE_GROUPS:
            # Fetch all groups, not only those in the root group. Every group of a template
            # is created including its parents, which Zabbix does not create on import
            self._existing_template_groups = [
                t["name"] for t in self._zabbix.get_template_group()
            ]

    async def _export_template(self, template: dict) -> str:
        """
        Export a single template as YAML, temporary connection problems are retried
        """

        def log_retry(state: RetryCallState):
            error = state.outcome.exception() if state.outcome else None
            logger.warning(
                "Error exporting template %s, trying again in %d seconds: %s",
                template["host"],
                state.upcoming_sleep,
                str(error) or repr(error),
            )

        try:
            async for attempt in AsyncRetrying(
                retry=retry_if_exception(is_temporary_error),
                stop=stop_after_attempt(EXPORT_ATTEMPTS),
                wait=EXPORT_WAIT,
                before_sleep=log_retry,
                reraise=True,
            ):
                with attempt:
                    response = await self._zabbix.export_template_async(
                        [template["templateid"]]
                    )
        except (APIRequestError, ProcessingError, ClientError, TimeoutError) as e:
            # Continuing would make it look like the template was deleted from Zabbix
            raise ZabbixError(
                f"Could not export template {template['host']}: {str(e) or repr(e)}"
            ) from e

        return response["result"]

    async def zabbix_export(self, templates: list[dict]):
        batches = [
            templates[i : i + self.settings.BATCH_SIZE]
            for i in range(0, len(templates), self.settings.BATCH_SIZE)
        ]

        for batch_index, batch in enumerate(batches):
            logger.info("Processing batch %d/%d", batch_index + 1, len(batches))
            exports = await asyncio.gather(*(self._export_template(t) for t in batch))

            for template, export in zip(batch, exports, strict=True):
                export_yaml = yaml.load(StringIO(export))

                if "templates" not in export_yaml["zabbix_export"]:
                    logger.warning(
                        "Template %s no longer exists in Zabbix", template["host"]
                    )
                    continue

                zabbix_template = Template.from_zabbix(
                    export_yaml["zabbix_export"], self.settings
                )

                if not self.object_validation(zabbix_template):
                    continue

                zabbix_template.save()
                logger.info("Exported Zabbix template: %s", zabbix_template.name)

    async def templates_to_cache(self) -> list[dict]:
        """
        Export Zabbix templates to the cache
        """
        if not self.settings.SYNC_TEMPLATES:
            return []

        search = (
            self.get_whitelist()
            if not self._use_regex() and self.get_whitelist()
            else None
        )
        templates = self._zabbix.get_templates(
            [self.settings.ROOT_TEMPLATE_GROUP], search
        )

        logger.info("Found %d templates in Zabbix", len(templates))
        logger.debug("Found Zabbix templates: %s", [t["host"] for t in templates])

        await self.zabbix_export(templates)
        return templates

    def object_validation(self, template) -> bool:
        """
        Validation steps to perform on a template before it is imported into Zabbix
        """
        if not super().object_validation(template) or not template:
            return False

        zabbix_version = self._zabbix.get_server_version()

        if (
            not self.settings.IGNORE_TEMPLATE_VERSION
            and template.zabbix_version.split(".")[0:2]
            != zabbix_version.split(".")[0:2]
        ):
            logger.warning(
                "Template %s: %s must match Zabbix release %s",
                template.name,
                template.zabbix_version,
                ".".join(zabbix_version.split(".")[0:2]),
            )
            return False

        return True

    def _import_template(self, template: Template):
        """
        Import a single template into Zabbix

        :param template: Template object to import
        """
        if self.settings.CREATE_TEMPLATE_GROUPS:
            # Create all parent template groups if they don't exist
            for group_path in template.groups:
                for index, _ in enumerate(group_path):
                    full_name = group_path[0 : index + 1]
                    group = "/".join(full_name)

                    if group in self._existing_template_groups:
                        logger.debug(
                            "Template group %s already exists, skipping creation", group
                        )
                        continue

                    logger.info("Creating template group: %s", group)
                    self._zabbix.create_template_group(group)
                    self._existing_template_groups.append(group)

        self._zabbix.import_template(template)

    def import_file_changes(
        self, changed_files: list[str]
    ) -> tuple[list[str], list[str]]:
        """
        Import templates into Zabbix based on changed files.
        Changes are parsed and validated before importing.

        :param changed_files: List of changed files

        :return: Tuple of imported template UUIDs and failed template UUIDs
        """
        templates: list[Template] = []

        if self.settings.SYNC_TEMPLATES is False:
            return ([], [])

        for file in changed_files:
            if not self.read_validation(file):
                continue

            template = Template.open(file, self.settings)

            if not template or not template.is_template:
                logger.warning("Could not load file %s as a template", file)
                continue

            self._git_template_ids.update(template.template_ids)

            if not self.object_validation(template):
                continue

            templates.append(template)
            logger.info("Detected change in template: %s", template.name)

        # Group templates by level
        templates = sorted(templates, key=lambda tl: tl.level(templates))

        retry_templates: list[Template] = []
        success_templates: list[str] = []
        failed_templates: list[str] = []

        # Import the templates
        if not self.settings.DRY_RUN:
            for template in templates:
                try:
                    logger.info(
                        "Importing %s, level %d",
                        template.name,
                        template.level(templates),
                    )
                    self._import_template(template)
                    success_templates.extend(template.template_ids)
                except (APIRequestError, ProcessingError) as e:
                    logger.warning(
                        "Error importing template %s, will try to import later",
                        template.name,
                    )
                    logger.debug("Error details: %s", e)
                    retry_templates.append(template)
        else:
            # Dry-run is enabled, don't import but increment success count
            for t in templates:
                if t.template_ids:
                    success_templates.extend(t.template_ids)

        if retry_templates:
            for template in retry_templates:
                try:
                    logger.info(
                        "Importing %s, level %d after previous failure",
                        template.name,
                        template.level(templates),
                    )
                    self._import_template(template)

                    success_templates.extend(template.template_ids)
                except (APIRequestError, ProcessingError) as e:
                    logger.error("Error importing template %s: %s", template, e)

                    failed_templates.extend(template.template_ids)

        return (success_templates, failed_templates)

    def delete_file_changes(
        self,
        deleted_files: list[str],
        template_objects: list[dict],
    ) -> tuple[list[str], list[str]]:
        """
        Delete templates from Zabbix based on deleted files. Templates that are still in
        Git are kept, so changed files must be imported first.

        :param deleted_files: List of deleted files
        :param template_objects: List of template objects from Zabbix needed for deletion in current Zabbix instance

        :return: Tuple of deleted template names and UUIDs of templates that Zabbix refused to delete
        """
        if self.settings.SYNC_TEMPLATES is False:
            return ([], [])

        deletion_queue: list[Template] = []

        # Check if deleted files are templates and if they are still in Git, if not add to deletion queue
        for file in deleted_files:
            if not self.read_validation(file):
                continue

            template = Template.open(file, self.settings)

            if not template or not template.is_template:
                logger.warning("Could not open to be deleted file: %s", file)
                continue

            if not self.object_validation(template):
                continue

            if template.uuid in self._git_template_ids:
                logger.debug(
                    "Template %s is still in Git under a different name or path, skipping deletion",
                    template.name,
                )
                continue

            deletion_queue.append(template)
            logger.info("Added %s to deletion queue", template.name)

        # Delete templates in deletion queue
        deleted_template_names: list[str] = []
        failed_uuids: list[str] = []

        if deletion_queue:
            templates: dict[str, Template] = {}
            objects_by_uuid = {obj["uuid"]: obj for obj in template_objects}

            for t in deletion_queue:
                t_obj = objects_by_uuid.get(t.uuid)

                if not t_obj:
                    logger.warning(
                        "Template %s was not found in Zabbix, deletion skipped",
                        t.name,
                    )
                    continue

                check_hosts = not self.settings.LINKED_TEMPLATE_DELETION
                check_scope = not self.settings.OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION

                if check_hosts or check_scope:
                    host_count, out_of_scope = self.template_usage(
                        objects_by_uuid, t.uuid
                    )

                    if check_scope and out_of_scope:
                        logger.warning(
                            "Template %s is used by templates outside the ZabbixCI scope (%s) "
                            "and OUT_OF_SCOPE_LINKED_TEMPLATE_DELETION is disabled, deletion skipped",
                            t.name,
                            ", ".join(out_of_scope),
                        )
                        continue

                    if check_hosts and host_count > 0:
                        logger.warning(
                            "Template %s is used by %d hosts, directly or through linked templates, "
                            "and LINKED_TEMPLATE_DELETION is disabled, deletion skipped",
                            t.name,
                            host_count,
                        )
                        continue

                templates[t_obj["templateid"]] = t

            logger.info("Deleting %d templates from Zabbix", len(templates))

            failed_ids: list[str] = []

            if not self.settings.DRY_RUN:
                failed_ids = delete_assets(
                    self._zabbix.delete_templates,
                    {template_id: t.name for template_id, t in templates.items()},
                    "template",
                )

            for template_id, t in templates.items():
                if template_id in failed_ids:
                    failed_uuids.append(t.uuid)
                else:
                    deleted_template_names.append(t.name)

        return (deleted_template_names, failed_uuids)

    @staticmethod
    def template_usage(
        objects_by_uuid: dict[str, dict], template_uuid: str
    ) -> tuple[int, list[str]]:
        """
        Walk the templates that use this template, directly or through other templates,
        and count the hosts that use any of them.

        Zabbix lists the templates that use a template in its `templates` property.
        A template outside the ZabbixCI scope (root template group and whitelist)
        is not part of `objects_by_uuid`, so its hosts and the templates that use it
        cannot be checked. Those templates are returned as out of scope, and their
        hosts are not part of the host count.

        :param objects_by_uuid: Template objects from Zabbix, keyed by UUID
        :param template_uuid: UUID of the template to check
        :return: Tuple of the host count within scope and the names of out of scope templates
        """
        host_count = 0
        out_of_scope: list[str] = []
        seen: set[str] = set()
        queue = [template_uuid]

        while queue:
            uuid = queue.pop()

            if uuid in seen:
                continue

            seen.add(uuid)
            t_obj = objects_by_uuid[uuid]
            host_count += int(t_obj.get("hosts", 0))

            for user in t_obj.get("templates", []):
                if user["uuid"] in objects_by_uuid:
                    queue.append(user["uuid"])
                elif user["uuid"] not in seen:
                    seen.add(user["uuid"])
                    out_of_scope.append(user.get("host", user["uuid"]))

        return host_count, out_of_scope
