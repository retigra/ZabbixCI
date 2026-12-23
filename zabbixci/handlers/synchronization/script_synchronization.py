import logging

from zabbixci.assets.script import Script
from zabbixci.handlers.synchronization.deletion import delete_assets
from zabbixci.handlers.validation.script_validation import ScriptValidationHandler
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbix.zabbix import Zabbix

logger = logging.getLogger(__name__)


class ScriptHandler(ScriptValidationHandler):
    """
    Handler for importing scripts into Zabbix based on changed files. Includes validation steps based on self.settings.

    :param zabbix: Zabbix instance
    """

    _zabbix: Zabbix

    def __init__(self, zabbix: Zabbix, settings: ApplicationSettings):
        super().__init__(settings)
        self._zabbix = zabbix

    def script_to_cache(self) -> list[Script]:
        """
        Export Zabbix scripts to cache.
        """
        if not self.settings.SYNC_SCRIPTS:
            return []

        # The whitelist can contain menu paths, which the Zabbix API can't filter on.
        # Scripts are filtered by object_validation instead
        scripts = self._zabbix.get_scripts()

        logger.info("Found %s script(s) in Zabbix", len(scripts))

        script_objects = []

        for script in scripts:
            script_object = Script.from_zabbix(script, self.settings)

            if not self.object_validation(script_object):
                continue

            if self.settings.SCRIPT_WITHOUT_USRGRP and script_object.usrgrpid:
                script_object.usrgrpid = self._zabbix.get_user_group(
                    self.settings.SCRIPT_DEFAULT_USRGRP
                )["name"]
            elif script_object.usrgrpid:
                script_object.usrgrpid = self._zabbix.get_user_group_id(
                    script_object.usrgrpid
                )["name"]

            script_object.save()
            script_objects.append(script_object)

        return script_objects

    def import_file_changes(
        self,
        changed_files: list[str],
        script_objects: list[Script],
    ) -> tuple[list[str], list[str]]:
        """
        Import scripts into Zabbix based on changed files.

        :param changed_files: List of changed files
        :param script_objects: List of script objects from Zabbix, needed for choice between creation or update

        :return: Tuple of imported script names and failed script names
        """
        scripts: list[Script] = []

        if not self.settings.SYNC_SCRIPTS:
            return ([], [])

        for file in changed_files:
            if not self.read_validation(file):
                continue

            script = Script.open(file, self.settings)

            if not self.object_validation(script):
                continue

            scripts.append(script)
            logger.info("Detected change in script: %s", script.unique_name)

        def __import_script(script_obj: Script):
            script = Script(**script_obj.__dict__)

            logger.debug(
                "usrgrpid for script %s is %s", script.unique_name, script.usrgrpid
            )

            try:
                script.usrgrpid = self._zabbix.get_user_group(script.usrgrpid)[
                    "usrgrpid"
                ]
            except IndexError:
                logger.warning(
                    "User group not found for %s, using default %s. User group will not be synchronized with git",
                    script.unique_name,
                    self.settings.SCRIPT_DEFAULT_USRGRP,
                )
                script.usrgrpid = self._zabbix.get_user_group(
                    self.settings.SCRIPT_DEFAULT_USRGRP
                )["usrgrpid"]

            if script.unique_name in [t.unique_name for t in script_objects]:
                logger.info("Updating: %s", script.unique_name)

                old_script = next(
                    filter(
                        lambda dt: (
                            dt.unique_name == script.unique_name
                            and script.menu_path == dt.menu_path
                        ),
                        script_objects,
                    )
                )

                return self._zabbix.update_script(
                    {
                        "scriptid": old_script.scriptid,
                        **script.zabbix_dict,
                    }
                )
            else:
                logger.info("Creating: %s", script.unique_name)
                return self._zabbix.create_script(script.zabbix_dict)

        failed_scripts: list[Script] = []

        # Import the scripts
        for script in scripts:
            if not self.settings.DRY_RUN:
                try:
                    __import_script(script)
                except Exception as e:
                    logger.warning(
                        "Error importing script %s, will try to import later",
                        script.unique_name,
                    )
                    logger.debug("Error details: %s", e)
                    failed_scripts.append(script)

        failed_names: list[str] = []

        if failed_scripts:
            for script in failed_scripts:
                try:
                    __import_script(script)
                except Exception as e:
                    logger.exception(
                        "Error importing script %s: %s", script.unique_name, e
                    )
                    failed_names.append(script.unique_name)

        imported_names = [
            script.unique_name
            for script in scripts
            if script.unique_name not in failed_names
        ]

        return (imported_names, failed_names)

    def delete_file_changes(
        self,
        deleted_files: list[str],
        imported_script_names: list[str],
        script_objects: list[Script],
    ) -> tuple[list[str], list[str]]:
        """
        Delete scripts from Zabbix based on deleted files.

        :param deleted_files: List of deleted files
        :param imported_script_names: List of imported script names
        :param script_objects: List of script objects from Zabbix, needed for deletion

        :return: Tuple of deleted script names and script names that Zabbix refused to delete
        """
        deletion_queue: list[str] = []

        if not self.settings.SYNC_SCRIPTS:
            return ([], [])

        for file in deleted_files:
            if not self.read_validation(file):
                continue

            script = Script.open(file, self.settings)

            if not script:
                logger.warning("Could not open to be deleted file: %s", file)
                continue

            if not self.object_validation(script):
                continue

            if script.unique_name in imported_script_names:
                logger.debug(
                    "Script %s was just imported, skipping deletion", script.unique_name
                )
                continue

            deletion_queue.append(script.unique_name)
            logger.info("Added %s to deletion queue", script.unique_name)

        failed_names: list[str] = []

        if deletion_queue:
            scripts = {
                t.scriptid: t.unique_name
                for t in script_objects
                if t.unique_name in deletion_queue
            }

            logger.info("Deleting %s script(s) from Zabbix", len(scripts))

            if not self.settings.DRY_RUN:
                failed_names = [
                    scripts[failed_id]
                    for failed_id in delete_assets(
                        self._zabbix.delete_scripts, scripts, "script"
                    )
                ]

        deleted_names = [name for name in deletion_queue if name not in failed_names]

        return (deleted_names, failed_names)
