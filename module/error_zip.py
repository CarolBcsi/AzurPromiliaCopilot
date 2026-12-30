"""
log/error/<time>_<config>.zip, what players post when something fails.
"""
import io
import os
import platform
import zipfile
from datetime import datetime

from alasio.ext import env
from alasio.ext.cache import cached_property_threadsafe
from alasio.logger import logger
from alasio.logger.error import ErrorZipWriter, extract_last_task

from module.base.lang import game_lang
from module.base.private import hide_names, is_login_banner, learn_from_plate, privacy_mask
from module.device.device_info import device_line
from module.pause import apc_version


def error_header(config, device=None):
    """
    Args:
        config (Config):
        device (Device):

    Returns:
        str: 'APC 0.4.15 | client cn (auto) | ADB | Windows 11 AMD64 | MuMuPlayer12 (port) | Android 12 ...': what a
            reader has to know first and nothing personal, no device address, path or name
    """
    game = config.Game
    if game.Platform == 'cloud_web':
        backend = f'cloud ({config.CloudGame.Provider})'
    else:
        backend = 'ADB'
    # PackageName is a choice from a list ('custom' for a package the player typed)
    return ' | '.join([
        f'APC {apc_version() or "unknown"}',
        f'client {game_lang()} ({game.PackageName})',
        backend,
        f'{platform.system()} {platform.release()} {platform.machine()}',
    ] + [line for line in [device_line(device)] if line])


class ErrorZip(ErrorZipWriter):
    """
    Upstream compresses with LZMA, which unzip and the Windows Explorer can not open.
    """

    def __init__(self, file, header):
        super().__init__(file)
        self.header = header

    @cached_property_threadsafe
    def zipfile(self):
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        return zipfile.ZipFile(self.file, mode='w', compression=zipfile.ZIP_DEFLATED, compresslevel=6)

    def add_log(self, file, arcname='log.txt'):
        with self.zipfile.open(arcname, mode='w') as target_fd:
            target_fd.write(f'{self.header}\n'.encode())
            task = io.BytesIO()
            extract_last_task(file, task)
            target_fd.write(hide_names(task.getvalue()))


def save_error_zip(config, device):
    """
    As upstream, with masked screenshots, and a log that says which APC wrote it and opens with every unzip. Nothing
    with Error.SaveError off.

    Args:
        config (Config):
        device (Device): Of the task that failed, its last screenshots
    """
    if not config.Error.SaveError:
        return
    path = f'log/error/{datetime.now():%Y-%m-%d_%H-%M-%S-%f}_{config.config_name}.zip'
    logger.warning(f'Saving error: {path}')
    # Before they are masked: the log has to lose the nickname as well. A page may just fade in on another frame
    plates = [learn_from_plate(data['image']) for data in device.screenshot_deque]
    banner = any(is_login_banner(data['image']) for data in device.screenshot_deque)
    for data in device.screenshot_deque:
        data['image'] = privacy_mask(data['image'], plates=any(plates), banner=banner)
    with ErrorZip(env.PROJECT_ROOT.joinpath(path), error_header(config, device)) as archive:
        archive.add_log(logger._writer.file)
        for file, image in device.screenshot_deque_iter():
            archive.add_image(image, file)
