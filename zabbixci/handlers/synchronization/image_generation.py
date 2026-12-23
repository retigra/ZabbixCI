import logging

import regex

from zabbixci.cache.cache import Cache
from zabbixci.handlers.synchronization.imagemagick_synchronization import (
    ImagemagickHandler,
)
from zabbixci.handlers.validation.image_validation import ImageValidationHandler

logger = logging.getLogger(__name__)


class ImageGenerationHandler(ImageValidationHandler):
    """
    Handler for generating images in different sizes from the source files in the cache.
    Only uses files, so it does not require a Zabbix connection.
    """

    def _generate_images(self, source_type: str) -> list[str]:
        """
        Read icons from source dir and create different sizes for Zabbix.
        """
        if not Cache.exists(
            f"{self.settings.CACHE_PATH}/{self.settings.IMAGE_PREFIX_PATH}/source-{source_type}"
        ):
            logger.info("No %s icons found", source_type)
            return []

        file_paths = Cache.get_files(
            f"{self.settings.CACHE_PATH}/{self.settings.IMAGE_PREFIX_PATH}/source-{source_type}"
        )

        changed_files = []
        full_cache_path = Cache.real_path(self.settings.CACHE_PATH)

        for path in file_paths:
            # Skip non-image files
            if not self.is_image(path):
                logger.warning("Skipping non-image source file: %s", path)
                continue

            match_groups = regex.match(
                rf"({full_cache_path}\/{self.settings.IMAGE_PREFIX_PATH}\/source-{source_type}\/?.*)/(.+)\.(\w+)",
                path,
            )

            if not match_groups:
                logger.warning(
                    "Could not extract destination and file name from: %s", path
                )
                continue

            destination = match_groups.group(1).replace(
                f"source-{source_type}", source_type
            )
            file_name = match_groups.group(2)
            file_type = match_groups.group(3)

            if not file_name:
                logger.warning("Could not extract file name from: %s", path)
                continue

            Cache.makedirs(destination)

            created_paths = ImagemagickHandler.create_sized(
                path,
                destination,
                file_name,
                file_type,
                (
                    self.settings.get_icon_sizes()
                    if source_type == "icons"
                    else self.settings.get_background_sizes()
                ),
            )

            changed_files.extend(created_paths)

        return changed_files

    def generate_icons(self) -> list[str]:
        """
        Read icons from source dir and create different sizes for Zabbix.
        """
        return self._generate_images("icons")

    def generate_backgrounds(self) -> list[str]:
        """
        Read icons from source dir and create different sizes for Zabbix.
        """
        return self._generate_images("backgrounds")
