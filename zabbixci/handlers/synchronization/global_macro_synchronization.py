import logging

from zabbixci.assets.global_macro import GlobalMacro
from zabbixci.handlers.synchronization.deletion import delete_assets
from zabbixci.handlers.validation.global_macro_validation import (
    GlobalMacroValidationHandler,
)
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbix.zabbix import Zabbix

logger = logging.getLogger(__name__)


class GlobalMacroHandler(GlobalMacroValidationHandler):
    """
    Handler for importing global macros into Zabbix based on changed files.
    """

    _zabbix: Zabbix

    def __init__(self, zabbix: Zabbix, settings: ApplicationSettings):
        super().__init__(settings)
        self._zabbix = zabbix

    def global_macros_to_cache(self) -> list[GlobalMacro]:
        """
        Export Zabbix global macros to the cache.
        """
        if not self.settings.SYNC_GLOBAL_MACROS:
            return []

        search = (
            self.get_whitelist()
            if not self._use_regex() and self.get_whitelist()
            else None
        )

        macros = self._zabbix.get_global_macros(search)

        logger.info("Found %s global macro(s) in Zabbix", len(macros))

        macro_objects: list[GlobalMacro] = []

        for macro in macros:
            macro_object = GlobalMacro.from_zabbix(macro, self.settings)

            if not self.object_validation(macro_object):
                continue

            macro_object.save()
            macro_objects.append(macro_object)

        return macro_objects

    def import_file_changes(
        self,
        changed_files: list[str],
        macro_objects: list[GlobalMacro],
    ) -> tuple[list[str], list[str]]:
        """
        Import global macros into Zabbix based on changed files.

        :return: Tuple of imported macro names and failed macro names
        """
        if not self.settings.SYNC_GLOBAL_MACROS:
            return ([], [])

        macros: list[GlobalMacro] = []

        for file in changed_files:
            if not self.read_validation(file):
                continue

            macro = GlobalMacro.open(file, self.settings)

            if not self.object_validation(macro):
                continue

            macros.append(macro)
            logger.info("Detected change in global macro: %s", macro.name)

        def __import_macro(macro: GlobalMacro):
            payload: dict = {
                "description": macro.description,
                "type": int(macro.type),
            }

            # A missing value means it is unknown (secret macros), leave it untouched
            if macro.value is not None:
                payload["value"] = macro.value

            existing = next((m for m in macro_objects if m.name == macro.name), None)
            if existing and existing.global_macro_id:
                logger.info("Updating global macro: %s", macro.name)
                return self._zabbix.update_global_macro(
                    {"globalmacroid": str(existing.global_macro_id), **payload}
                )

            if macro.value is None:
                logger.warning(
                    "Creating global macro %s without a value, set it in Zabbix",
                    macro.name,
                )
                payload["value"] = ""

            logger.info("Creating global macro: %s", macro.name)
            return self._zabbix.create_global_macro({"macro": macro.name, **payload})

        failed_macros: list[GlobalMacro] = []

        for macro in macros:
            if self.settings.DRY_RUN:
                continue

            try:
                __import_macro(macro)
            except Exception as e:  # pragma: no cover - defensive retry pattern
                logger.warning(
                    "Error importing global macro %s, will try to import later",
                    macro.name,
                )
                logger.debug("Error details: %s", e)
                failed_macros.append(macro)

        failed_names: list[str] = []

        if failed_macros and not self.settings.DRY_RUN:
            for macro in failed_macros:
                try:
                    __import_macro(macro)
                except Exception as e:  # pragma: no cover - defensive retry pattern
                    logger.error("Error importing global macro %s: %s", macro.name, e)
                    failed_names.append(macro.name)

        imported_names = [
            macro.name for macro in macros if macro.name not in failed_names
        ]

        return (imported_names, failed_names)

    def delete_file_changes(
        self,
        deleted_files: list[str],
        imported_macro_names: list[str],
        macro_objects: list[GlobalMacro],
    ) -> tuple[list[str], list[str]]:
        """
        Delete global macros from Zabbix based on deleted files.

        :return: Tuple of deleted macro names and macro names that Zabbix refused to delete
        """
        if not self.settings.SYNC_GLOBAL_MACROS:
            return ([], [])

        deletion_queue: list[str] = []

        for file in deleted_files:
            if not self.read_validation(file):
                continue

            macro = GlobalMacro.open(file, self.settings)

            if not self.object_validation(macro):
                continue

            if macro.name in imported_macro_names:
                logger.debug(
                    "Global macro %s was just imported, skipping deletion", macro.name
                )
                continue

            deletion_queue.append(macro.name)
            logger.info("Added global macro %s to deletion queue", macro.name)

        failed_names: list[str] = []

        if deletion_queue:
            macros = {
                int(t.global_macro_id): t.name
                for t in macro_objects
                if t.name in deletion_queue and t.global_macro_id
            }

            logger.info("Deleting %s global macro(s) from Zabbix", len(macros))

            if not self.settings.DRY_RUN:
                failed_names = [
                    macros[failed_id]
                    for failed_id in delete_assets(
                        self._zabbix.delete_global_macros, macros, "global macro"
                    )
                ]

        deleted_names = [name for name in deletion_queue if name not in failed_names]

        return (deleted_names, failed_names)
