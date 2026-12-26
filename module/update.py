"""
The newest version of APC the updater has seen, for the words of a failure: a player on an old version is told to
update before anything else.

The updater runs in the backend and knows versions as commits of the release line only. module/gui/update_watch.py looks
the number up and writes config/update.json, a worker reads it here. No updater (a checkout, Docker, updates switched
off): no file, nothing is said.
"""
import json
import os
import re
import threading
import time

from alasio.ext import env
from alasio.logger import logger

from module.pause import apc_version

# Seconds between two times that are written down
CHECK_EVERY = 3600
_lock = threading.Lock()


def version_tuple(version):
    """
    Args:
        version (str): '0.4.15' or 'v0.4.15'

    Returns:
        tuple[int, ...]: () for anything but a release, e.g. 'v0.4.15+1a2b3c4' of a test build
    """
    match = re.fullmatch(r'v?(\d+(?:\.\d+)+)', str(version).strip())
    return tuple(int(part) for part in match.group(1).split('.')) if match else ()


def update_file():
    return os.path.join(str(env.PROJECT_ROOT), 'config', 'update.json')


def _read():
    """
    Returns:
        dict: {} if there is no file that can be read
    """
    try:
        with open(update_file(), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(**values):
    # The number comes from the thread of UpdateWatch, the time from the event loop
    with _lock:
        file = update_file()
        temp = f'{file}.tmp'
        data = _read() | values
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.replace(temp, file)


def save_newest(version):
    """
    Args:
        version (str): '0.4.16'
    """
    _save(newest=version)


def last_check():
    """
    Returns:
        int: Seconds since 1970 of the last check that got an answer, also of one before a restart. 0 if there was none
    """
    checked = _read().get('checked')
    return checked if isinstance(checked, int) and checked <= time.time() else 0


def save_check(now):
    """
    Args:
        now (int): Seconds since 1970. The checks are 5 min apart, it is written once an hour
    """
    if now - last_check() < CHECK_EVERY:
        return
    try:
        _save(checked=now)
    except OSError as e:
        logger.info(f'The time of the last update check was not saved: {type(e).__name__}')


def newer_version():
    """
    Returns:
        str: '0.4.16', '' if this is the newest version or nobody knows. The file of before an update says nothing any
            more, the number in it is not above the own one then
    """
    newest = _read().get('newest', '')
    own = version_tuple(apc_version())
    if own and version_tuple(newest) > own:
        return newest
    return ''
