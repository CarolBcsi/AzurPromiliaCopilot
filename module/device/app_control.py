import re

from alasio.ext.cache import cached_property
from alasio.logger import logger

from module.config.server import (
    all_valid_packages,
    detect_server_from_package,
    is_channel_sdk_package,
    is_promilia_package,
)
from module.device.connection import Connection
from module.exception import RequestHumanTakeover

# package: server_id across Official, Bilibili (B服), and all registered Android channels
VALID_PACKAGE = all_valid_packages()


class AppControl(Connection):
    @cached_property
    def package(self):
        """
        Package name of the game, from Game.PackageName / Game.CustomPackage or auto-detected on the device.

        Returns:
            str:
        """
        package = str(getattr(self.config, 'Game_PackageName', 'auto') or 'auto').strip()
        custom = str(getattr(self.config, 'Game_CustomPackage', '') or '').strip()
        if package == 'custom':
            if custom:
                spec = detect_server_from_package(custom)
                logger.attr('ChannelServer', spec.name if spec else f'自定义渠道 ({custom})')
                return custom
            logger.critical('Game.PackageName is set to custom, but Game.CustomPackage is empty')
            raise RequestHumanTakeover
        if package and package != 'auto':
            spec = detect_server_from_package(package)
            if spec is not None:
                logger.attr('ChannelServer', spec.name)
            return package

        output = self.adb_shell('pm list packages')
        installed = set(re.findall(r'package:(\S+)', output))
        found = [p for p in VALID_PACKAGE if p in installed]
        extra = sorted(p for p in installed if p not in VALID_PACKAGE and is_promilia_package(p))
        found.extend(extra)
        logger.attr('InstalledGame', found)
        if len(found) == 1:
            spec = detect_server_from_package(found[0])
            if spec is not None:
                logger.attr('ChannelServer', spec.name)
            return found[0]
        if len(found) > 1:
            fg = self.app_current()
            if fg in found:
                spec = detect_server_from_package(fg)
                logger.info(f'Multiple game packages installed {found}; locking onto foreground package {fg}')
                if spec is not None:
                    logger.attr('ChannelServer', spec.name)
                return fg
            logger.critical(
                f'Multiple game packages found: {found}, please select your channel in Game.PackageName'
            )
            raise RequestHumanTakeover
        logger.critical('Azur Promilia is not installed on this device')
        raise RequestHumanTakeover

    def app_current(self):
        """
        Returns:
            str: Package name of the focused app, or '' if unknown
        """
        output = self.adb_shell('dumpsys window | grep -E "mCurrentFocus|mFocusedApp"')
        res = re.search(r'mCurrentFocus=Window\{\S+ \S+ ([\w.]+)/', output)
        if res:
            return res.group(1)
        res = re.search(r'mFocusedApp=.*? ([\w.]+)/', output)
        if res:
            return res.group(1)
        return ''

    def app_is_running(self):
        """
        Returns:
            bool: If the game is the focused app
        """
        package = self.app_current()
        logger.attr('Package_name', package)
        return package == self.package

    def is_channel_sdk_focused(self) -> bool:
        """
        Returns:
            bool: True if a known channel account/SSO SDK window (Bilibili / Huawei / Xiaomi / vivo / OPPO / etc.)
                currently holds foreground focus while logging into the game.
        """
        return is_channel_sdk_package(self.app_current())

    def app_process_alive(self):
        return bool(self.adb_shell(f'pidof {self.package}').strip())

    def app_start(self):
        logger.info(f'App start: {self.package}')
        # monkey starts the launcher activity whatever its name is.
        # --pct-syskeys 0: on a device without physical keys monkey refuses to run otherwise
        # (** SYS_KEYS has no physical keys but with factor 2.0%.)
        output = self.adb_shell(
            f'monkey -p {self.package} -c android.intent.category.LAUNCHER --pct-syskeys 0 1')
        if 'Events injected: 1' in output:
            return
        logger.warning(f'monkey did not start the game: {output.strip()[-200:]}')
        # Start the launcher activity by its name
        output = self.adb_shell(
            f'cmd package resolve-activity --brief -c android.intent.category.LAUNCHER {self.package}')
        res = re.search(r'^([\w.]+/[\w.$]+)\s*$', output, re.MULTILINE)
        if not res:
            logger.critical(f'Cannot find the launcher activity of {self.package}')
            raise RequestHumanTakeover
        self.adb_shell(f'am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -n {res.group(1)}')

    def app_stop(self):
        logger.info(f'App stop: {self.package}')
        self.adb_shell(f'am force-stop {self.package}')
