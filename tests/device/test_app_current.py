"""
Which app is in front, read from `dumpsys window`. For two hours after an app froze, Android prints the windows of that
moment as well (LAST ANR), before the present ones and under the same headings. The layouts are those of Android 7, 9,
10 and 13.
"""
import re

import pytest

from module.device.app_control import AppControl

GAME = 'com.Yostar.AzurpromiliaJP'
PLAYER = f'{GAME}/com.yostar.sdk.bridge.YostarSDKPlayerAct'
HOME = 'com.android.launcher3'
LAUNCHER = f'{HOME}/com.android.launcher3.uioverrides.QuickstepLauncher'
ANR = """WINDOW MANAGER LAST ANR (dumpsys window lastanr)
  ANR time: 2026-12-25 03:25:19
  Reason: 1a2b3c4 is not responding. Waited 5004ms for KeyEvent
"""
DISPLAYS = 'WINDOW MANAGER DISPLAY CONTENTS (dumpsys window displays)\n'
WINDOWS = 'WINDOW MANAGER WINDOWS (dumpsys window windows)\n'
POLICY = 'WINDOW MANAGER POLICY STATE (dumpsys window policy)\n'


def focus(activity):
    return (f'  mCurrentFocus=Window{{1a2b3c4 u0 {activity}}}\n'
            f'  mFocusedApp=ActivityRecord{{5d6e7f8 u0 {activity}}} t85}}\n')


def new_layout(now, frozen=None):
    """Android 10 and later: the focus is part of the displays"""
    return (ANR + DISPLAYS + focus(frozen) if frozen else '') + POLICY + DISPLAYS + focus(now) + WINDOWS


def old_layout(now, frozen=None):
    """Up to Android 9: the focus is part of the windows, which come after the displays; in the snapshot before them"""
    return (ANR + focus(frozen) + DISPLAYS if frozen else '') + POLICY + DISPLAYS + WINDOWS + focus(now)


def device(output, package=GAME):
    app = AppControl.__new__(AppControl)
    app.package = package

    def adb_shell(cmd):
        # What the grep of the command lets through
        pattern = re.search(r'^dumpsys window \| grep -E "(.*)"$', cmd).group(1)
        return ''.join(line for line in output.splitlines(keepends=True) if re.search(pattern, line))

    app.adb_shell = adb_shell
    return app


@pytest.mark.parametrize('layout', [new_layout, old_layout])
class TestFrozenOnce:
    def test_no_app_froze(self, layout):
        assert device(layout(PLAYER)).app_is_running()
        assert device(layout(LAUNCHER)).app_current() == HOME

    def test_the_game_froze_and_is_closed(self, layout):
        app = device(layout(LAUNCHER, frozen=PLAYER))
        assert app.app_current() == HOME and not app.app_is_running()

    def test_another_app_froze_and_the_game_is_in_front(self, layout):
        app = device(layout(PLAYER, frozen=LAUNCHER))
        assert app.app_current() == GAME and app.app_is_running()

    def test_nothing_in_front(self, layout):
        # A moment between two apps: the snapshot is no answer then either
        output = layout(PLAYER, frozen=PLAYER)
        head, heading, now = output.rpartition(DISPLAYS)
        now = re.sub(r'(mCurrentFocus|mFocusedApp)=.*', r'\1=null', now)
        app = device(head + heading + now)
        assert app.app_current() == '' and not app.app_is_running()


@pytest.mark.parametrize('output', [WINDOWS + focus(PLAYER), WINDOWS + focus(PLAYER) + DISPLAYS])
def test_no_snapshot_in_any_order(output):
    # Without the heading, or with the focus before the only one: nothing is cut off
    app = device(output)
    assert app.app_current() == GAME and app.app_is_running()


def test_first_display_first():
    # A second display, e.g. of a screen recorder, has a focus of its own
    app = device(DISPLAYS + focus(PLAYER) + focus(LAUNCHER))
    assert app.app_current() == GAME


def test_nothing_read():
    assert device('').app_current() == ''
