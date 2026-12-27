"""
Downloads item icons the first time they are needed, and keeps them in Archipelago's cache folder
"""
from concurrent.futures import ThreadPoolExecutor
import logging
import os

import Utils
from ..item.item_icons import ICON_BASE_URL


logger = logging.getLogger("Starcraft2")

_download_pool = ThreadPoolExecutor(2, thread_name_prefix="sc2_icons")
_requested_icons: set[str] = set()
"""Icons are only requested once per session, so that failed downloads aren't repeated endlessly"""


def _download_icon(icon_path: str, file_path: str) -> None:
    import requests
    try:
        response = requests.get(ICON_BASE_URL + icon_path, timeout=15.0)
        response.raise_for_status()
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        # Move the file into place when it's complete, so that partial files are never displayed
        temporary_path = file_path + ".part"
        with open(temporary_path, "wb") as fp:
            fp.write(response.content)
        os.replace(temporary_path, file_path)
    except (requests.RequestException, OSError) as error:
        logger.debug(f"Could not download icon {icon_path}: {error}")


def get_icon_file(icon_path: str) -> str | None:
    """
    Returns the path of the icon on disk.
    If it isn't available yet, returns None and starts downloading it in the background.
    """
    file_path = Utils.cache_path("sc2_icons", *icon_path.split("/"))
    if os.path.isfile(file_path):
        return file_path
    if icon_path not in _requested_icons:
        _requested_icons.add(icon_path)
        _download_pool.submit(_download_icon, icon_path, file_path)
    return None
