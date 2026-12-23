import logging

from zabbixci.assets.icon_map import IconMap
from zabbixci.cache.filesystem import Filesystem
from zabbixci.handlers.validation.validation_handler import Handler

logger = logging.getLogger(__name__)


class IconMapValidationHandler(Handler):
    """
    Handler for importing icon maps into Zabbix based on changed files. Includes validation steps based on self.settings.
    """

    def get_whitelist(self):
        return self.settings.get_icon_map_whitelist()

    def get_blacklist(self):
        return self.settings.get_icon_map_blacklist()

    def read_validation(self, changed_file: str) -> bool:
        """
        Validation steps to perform on a changed file before it is processed as a icon_map.
        """
        # Icon maps refer to icons, without them icon maps can't be exported or imported.
        # Ignore the files, otherwise they are seen as deleted
        if not self.settings.SYNC_ICONS:
            return False

        if not changed_file.endswith(".yaml"):
            return False

        # Check if file is within the desired path
        if not Filesystem.is_within(
            changed_file,
            f"{self.settings.CACHE_PATH}/{self.settings.ICON_MAP_PREFIX_PATH}",
        ):
            logger.debug(
                "Skipping .yaml file %s outside of icon_map prefix path", changed_file
            )
            return False

        return True

    def object_validation(self, icon_map: IconMap | None) -> bool:
        if not icon_map:
            return False

        if self.enforce_whitelist(icon_map.name):
            logger.debug("Skipping icon_map %s not in whitelist", icon_map.name)
            return False

        if self.enforce_blacklist(icon_map.name):
            logger.debug("Skipping icon_map %s in blacklist", icon_map.name)
            return False

        return True
