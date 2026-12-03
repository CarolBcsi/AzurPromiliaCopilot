import time

import numpy as np
import pytest
from alasio.testing.screenshot import image

from module.exception import RequestHumanTakeover
from tasks.tool.device_check import DeviceCheck, evaluate_screenshot


class FakeDevice:
    """
    The device calls of the check: one screenshot, canned shell outputs, a screenshot method that
    takes `cost` seconds of the fake clock
    """
    serial = '127.0.0.1:16384'
    sdk_ver = 32
    package = 'com.manjuu.promilia'

    def __init__(self, image, cost=0.05, running=True):
        self.image = image
        self.cost = cost
        self.running = running

    def adb_shell(self, cmd, timeout=20):
        if not isinstance(cmd, str):
            cmd = ' '.join(cmd)
        if cmd.startswith('getprop'):
            return {
                'getprop ro.product.manufacturer': 'Fake',
                'getprop ro.product.model': 'Phone',
                'getprop ro.build.version.release': '12',
                'getprop ro.product.cpu.abi': 'arm64-v8a',
            }[cmd] + '\n'
        if cmd.startswith('wm size'):
            return 'Physical size: 1280x720\nPhysical density: 240\n'
        if cmd.startswith('dumpsys package'):
            return '    versionName=1.0.0\n'
        raise AssertionError(f'Unexpected shell command: {cmd}')

    def get_orientation(self):
        return 0

    def stuck_record_add(self, button):
        pass

    def screenshot(self):
        height, width = self.image.shape[:2]
        if (width, height) != (1280, 720) and (height, width) != (1280, 720):
            # Screenshot.check_screen_size()
            raise RequestHumanTakeover
        return self.image

    def screenshot_method(self):
        time.sleep(self.cost)
        return self.image

    def app_is_running(self):
        return self.running

    def app_process_alive(self):
        return self.running


def test_evaluate_screenshot():
    assert evaluate_screenshot(0.05) == 'Ultra Fast'
    assert evaluate_screenshot(0.15) == 'Very Fast'
    assert evaluate_screenshot(0.4) == 'Medium'
    assert evaluate_screenshot(0.9) == 'Very Slow'
    assert evaluate_screenshot(1.5) == 'Ultra Slow'


class TestPageName:
    @image('base/world_day.webp')
    def test_world(self, check: DeviceCheck):
        assert check.page_name() == 'page_main'

    @image('base/menu.webp')
    def test_menu(self, check: DeviceCheck):
        assert check.page_name() == 'page_menu'

    @image('base/popup_confirm.webp')
    def test_unknown(self, check: DeviceCheck):
        assert check.page_name() == ''


class TestRun:
    @image('base/world_day.webp')
    def test_all_checks_pass(self, check: DeviceCheck, clock):
        check.device = FakeDevice(check.device.image)
        check.run()

    @image('base/world_day.webp')
    def test_problems_fail_the_run(self, check: DeviceCheck, clock):
        check.device = FakeDevice(check.device.image, cost=0.8)
        assert len(check.check_screenshot()) == 1
        with pytest.raises(RequestHumanTakeover):
            check.run()

    def test_black_screen(self, clock):
        black = np.zeros((720, 1280, 3), dtype=np.uint8)
        check = DeviceCheck.__new__(DeviceCheck)
        check.device = FakeDevice(black)
        assert len(check.check_display()) == 1

    def test_wrong_resolution(self, clock):
        check = DeviceCheck.__new__(DeviceCheck)
        check.device = FakeDevice(np.zeros((1080, 1920, 3), dtype=np.uint8))
        problems = check.check_display()
        assert len(problems) == 1
        assert '1280x720' in problems[0]

    def test_game_not_running_is_no_problem(self, clock):
        check = DeviceCheck.__new__(DeviceCheck)
        check.device = FakeDevice(np.zeros((720, 1280, 3), dtype=np.uint8), running=False)
        assert check.check_game() == []
        assert check.check_page() == []
