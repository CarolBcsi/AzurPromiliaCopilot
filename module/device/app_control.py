import re

from alasio.ext.cache import cached_property
from alasio.logger import logger

from module.device.connection import Connection
from module.exception import RequestHumanTakeover

# package: server
VALID_PACKAGE = {
    'com.manjuu.promilia': 'CN-Official',
}


class AppControl(Connection):
    @cached_property
    def package(self):
        """
        Package name of the game, from Game.PackageName or detected from the device

        Returns:
            str:
        """
        package = getattr(self.config, 'Game_PackageName', 'auto')
        if package and package != 'auto':
            return package

        output = self.adb_shell('pm list packages')
        installed = set(re.findall(r'package:(\S+)', output))
        found = [p for p in VALID_PACKAGE if p in installed]
        logger.attr('InstalledGame', found)
        if len(found) == 1:
            return found[0]
        if not found:
            logger.critical('Azur Promilia is not installed on this device')
        else:
            logger.critical(f'Multiple game packages found: {found}, please set Game.PackageName')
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
