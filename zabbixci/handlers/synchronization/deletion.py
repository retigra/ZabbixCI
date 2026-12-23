import logging
from collections.abc import Callable
from typing import TypeVar

from zabbix_utils import APIRequestError

logger = logging.getLogger(__name__)

ID = TypeVar("ID", int, str)


def delete_assets(
    delete: Callable[[list[ID]], object], assets: dict[ID, str], asset_type: str
) -> list[ID]:
    """
    Delete assets from Zabbix, and log the ones that Zabbix refuses to delete.

    Zabbix deletes all assets of a request or none of them. When the request is refused,
    the assets are deleted one by one, so a refused asset does not block the others.
    Other errors, such as a lost connection, are raised.

    :param delete: Zabbix delete method, takes a list of ids
    :param assets: Names of the assets to delete, keyed by Zabbix id
    :param asset_type: Name of the asset type, used for logging

    :return: List of ids that were not deleted
    """
    if not assets:
        return []

    if len(assets) > 1:
        try:
            delete(list(assets))
            return []
        except APIRequestError as e:
            logger.debug("Deleting every %s separately, Zabbix: %s", asset_type, e)

    failed: list[ID] = []

    for asset_id, name in assets.items():
        try:
            delete([asset_id])
        except APIRequestError as e:
            logger.error("Error deleting %s %s: %s", asset_type, name, e)
            failed.append(asset_id)

    return failed
