import re
import time

import cv2
import numpy as np
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.device.screenshot import SCREEN_SIZE
from module.exception import RequestHumanTakeover
from tasks.base.page import Page
from tasks.base.ui import UI


def evaluate_screenshot(cost):
    """
    Speed of a screenshot method, the grades of ALAS module/daemon/benchmark.py

    Args:
        cost (float): Seconds per screenshot

    Returns:
        str:
    """
    for limit, text in (
            (0.100, 'Ultra Fast'),
            (0.200, 'Very Fast'),
            (0.300, 'Fast'),
            (0.500, 'Medium'),
            (0.750, 'Slow'),
            (1.000, 'Very Slow'),
    ):
        if cost < limit:
            return text
    return 'Ultra Slow'


class DeviceCheck(UI):
    """
    A look at the device APC runs on, a tool like ALAS Benchmark: the device, the display, the game,
    the screenshot speed and whether APC knows the screen the game shows. It only reads, it never
    touches the game.
    """
    # Screenshots timed, the average is taken over the best of them (ALAS Benchmark: 15 / 80%)
    SCREENSHOT_TOTAL = 10
    SCREENSHOT_BEST = 8
    # Slower than this, every task waits noticeably for the screen
    SCREENSHOT_SLOW = 0.5

    def getprop(self, name):
        return self.device.adb_shell(['getprop', name]).strip()

    def check_device(self):
        """
        Returns:
            list[str]: Problems found
        """
        logger.hr('Device', level=2)
        logger.attr('Serial', self.device.serial)
        logger.attr('Model', f'{self.getprop("ro.product.manufacturer")} {self.getprop("ro.product.model")}')
        logger.attr('Android', f'{self.getprop("ro.build.version.release")} (SDK {self.device.sdk_ver})')
        logger.attr('ABI', self.getprop('ro.product.cpu.abi'))
        return []

    def check_display(self):
        """
        Returns:
            list[str]: Problems found
        """
        logger.hr('Display', level=2)
        problems = []
        output = self.device.adb_shell('wm size; wm density')
        for line in output.splitlines():
            line = line.strip()
            if line:
                logger.info(line)
        logger.attr('Orientation', self.device.get_orientation())

        try:
            image = self.device.screenshot()
        except RequestHumanTakeover:
            # check_screen_size() logged the size
            problems.append(f'The resolution is not {SCREEN_SIZE[0]}x{SCREEN_SIZE[1]}, '
                            f'set the emulator to {SCREEN_SIZE[0]}x{SCREEN_SIZE[1]} landscape')
            return problems
        height, width = image.shape[:2]
        if (width, height) != SCREEN_SIZE:
            # Still portrait after the retry of the device
            problems.append(f'The screen is {width}x{height}, '
                            f'set the emulator to {SCREEN_SIZE[0]}x{SCREEN_SIZE[1]} landscape')
        if sum(cv2.mean(image)[:3]) < 1:
            problems.append('The screenshot is pure black, the emulator may hide its screen from adb '
                            '(try another render mode of the emulator) or the game is loading')
        return problems

    def check_game(self):
        """
        Returns:
            list[str]: Problems found
        """
        logger.hr('Game', level=2)
        try:
            package = self.device.package
        except RequestHumanTakeover:
            # AppControl.package logged what it found
            return ['Azur Promilia is not installed, or several clients are: set Game.PackageName']
        logger.attr('Package', package)
        output = self.device.adb_shell(f'dumpsys package {package} | grep versionName')
        res = re.search(r'versionName=(\S+)', output)
        logger.attr('Version', res.group(1) if res else 'unknown')
        if self.device.app_is_running():
            logger.info('The game is in the foreground')
        elif self.device.app_process_alive():
            logger.info('The game runs in the background, the scheduler brings it to the front')
        else:
            logger.info('The game is not running, the scheduler starts it')
        return []

    def check_screenshot(self):
        """
        Time the screenshot method, as ALAS Benchmark does.

        Returns:
            list[str]: Problems found
        """
        logger.hr('Screenshot', level=2)
        logger.attr('ScreenshotMethod', self.config.Emulator.ScreenshotMethod)
        costs = []
        for n in range(1, self.SCREENSHOT_TOTAL + 1):
            start = time.perf_counter()
            self.device.screenshot_method()
            cost = time.perf_counter() - start
            logger.attr(f'{n:02d}/{self.SCREENSHOT_TOTAL}', f'{cost:.3f}s')
            costs.append(cost)
        average = float(np.mean(sorted(costs)[:self.SCREENSHOT_BEST]))
        logger.attr('Screenshot', f'{average:.3f}s ({evaluate_screenshot(average)}), '
                                  f'best {self.SCREENSHOT_BEST} of {self.SCREENSHOT_TOTAL}')
        if average >= self.SCREENSHOT_SLOW:
            return [f'Screenshots are slow ({average:.3f}s), every task waits for the screen: '
                    f'close other programs or give the emulator more CPU']
        return []

    def check_page(self):
        """
        Whether APC knows the screen the game shows, from one screenshot, without a click.

        Returns:
            list[str]: Problems found
        """
        logger.hr('Page', level=2)
        if not self.device.app_is_running():
            logger.info('The game is not in the foreground, no page to check')
            return []
        self.device.screenshot()
        name = self.page_name()
        if name:
            logger.attr('Page', name)
            return []
        # Not a problem by itself: cutscenes, loading screens and many menus are no page of APC,
        # the tasks close them on their way to a page they know
        logger.attr('Page', 'unknown')
        logger.info('APC does not know this screen, run the check again on the world HUD (the main page) '
                    'to see whether APC recognizes the game')
        return []

    def page_name(self):
        """
        Returns:
            str: Name of the page the current screenshot shows, '' if APC does not know it
        """
        for page in Page.iter_pages():
            if page.check_button is None:
                continue
            if self.ui_page_appear(page):
                return page.name
        return ''

    @alasio_task('DeviceCheck')
    def run(self):
        logger.hr('Device check', level=1)
        problems = []
        problems += self.check_device()
        problems += self.check_display()
        problems += self.check_game()
        problems += self.check_screenshot()
        problems += self.check_page()

        logger.hr('Result', level=1)
        if problems:
            for problem in problems:
                logger.warning(problem)
            # The run ends as failed, the card of the tool says so
            raise RequestHumanTakeover(f'Device check found {len(problems)} problem(s)')
        logger.info('All checks passed')
