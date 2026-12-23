import logging

from zabbixci.assets.image import Image
from zabbixci.handlers.synchronization.deletion import delete_assets
from zabbixci.handlers.validation.image_validation import ImageValidationHandler
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbix.zabbix import Zabbix

logger = logging.getLogger(__name__)


class ImageHandler(ImageValidationHandler):
    """
    Handler for importing images into Zabbix based on changed files. Includes validation steps based on self.settings.

    :param zabbix: Zabbix instance
    """

    _zabbix: Zabbix

    def __init__(self, zabbix: Zabbix, settings: ApplicationSettings):
        super().__init__(settings)
        self._zabbix = zabbix

    def images_to_cache(self) -> list[Image]:
        """
        Export Zabbix images to the cache
        """
        if not self.settings.SYNC_ICONS and not self.settings.SYNC_BACKGROUNDS:
            return []

        search = (
            self.get_whitelist()
            if not self._use_regex() and self.get_whitelist()
            else None
        )

        images = self._zabbix.get_images(search)

        logger.info("Found %s image(s) in Zabbix", len(images))

        image_objects = []

        for image in images:
            image_object = Image.from_zabbix(image, self.settings)

            if not self.object_validation(image_object):
                continue

            image_object.save()
            image_objects.append(image_object.minify())

        return image_objects

    def import_file_changes(
        self, changed_files: list[str], image_objects: list[Image]
    ) -> tuple[list[str], list[str]]:
        """
        Import images into Zabbix based on changed files.
        Changes are parsed and validated before importing.

        :param changed_files: List of changed files
        :param image_objects: List of image objects from Zabbix, needed for choice between creation or update

        :return: Tuple of imported image names and failed image names
        """
        images: list[Image] = []

        if not self.settings.SYNC_ICONS and not self.settings.SYNC_BACKGROUNDS:
            return ([], [])

        for file in changed_files:
            if not self.read_validation(file):
                continue

            image = Image.open(file, self.settings)

            if not self.object_validation(image):
                continue

            images.append(image)
            logger.info("Detected change in image: %s", image.name)

        # Group images by level
        failed_images: list[Image] = []

        def __import_image(image: Image):
            if image.name in [t.name for t in image_objects]:
                logger.info("Updating: %s", image.name)

                old_image = next(
                    filter(lambda dt: dt.name == image.name, image_objects)
                )

                return self._zabbix.update_image(
                    {
                        "imageid": old_image.image_id,
                        "image": image.as_zabbix_dict()["image"],
                    }
                )
            else:
                logger.info("Creating: %s", image.name)
                return self._zabbix.create_image(image.as_zabbix_dict())

        # Import the images
        for image in images:
            if not self.settings.DRY_RUN:
                try:
                    __import_image(image)
                except Exception as e:
                    logger.warning(
                        "Error importing image %s, will try to import later",
                        image.name,
                    )
                    logger.debug("Error details: %s", e)
                    failed_images.append(image)

        failed_names: list[str] = []

        if failed_images:
            for image in failed_images:
                try:
                    __import_image(image)
                except Exception as e:
                    logger.error("Error importing image %s: %s", image.name, e)
                    failed_names.append(image.name)

        imported_names = [
            image.name for image in images if image.name not in failed_names
        ]

        return (imported_names, failed_names)

    def delete_file_changes(
        self,
        deleted_files: list[str],
        imported_image_names: list[str],
        image_objects: list[Image],
    ) -> tuple[list[str], list[str]]:
        """
        Delete images from Zabbix based on deleted files.

        :param deleted_files: List of deleted files
        :param imported_image_names: List of imported image names
        :param image_objects: List of image objects from Zabbix needed for deletion in current Zabbix instance

        :return: Tuple of deleted image names and image names that Zabbix refused to delete
        """
        deletion_queue: list[str] = []

        if not self.settings.SYNC_ICONS and not self.settings.SYNC_BACKGROUNDS:
            return ([], [])

        # Check if deleted files are images and if they are imported, if not add to deletion queue
        for file in deleted_files:
            if not self.read_validation(file):
                continue

            image = Image.open(file, self.settings)

            if not image:
                logger.warning("Could not open to be deleted file: %s", file)
                continue

            if not self.object_validation(image):
                continue

            if image.name in imported_image_names:
                logger.debug(
                    "Image %s was just imported, skipping deletion", image.name
                )
                continue

            deletion_queue.append(image.name)
            logger.info("Added %s to deletion queue", image.name)

        failed_names: list[str] = []

        if deletion_queue:
            images = {
                t.image_id: t.name
                for t in image_objects
                if t.name in deletion_queue and t.image_id
            }

            logger.info("Deleting %s images from Zabbix", len(images))

            if not self.settings.DRY_RUN:
                failed_names = [
                    images[failed_id]
                    for failed_id in delete_assets(
                        self._zabbix.delete_images, images, "image"
                    )
                ]

        deleted_names = [name for name in deletion_queue if name not in failed_names]

        return (deleted_names, failed_names)
