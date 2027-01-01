import os
import sys
import time
from itertools import count
from types import SimpleNamespace

import pytest

from tests.sim import FakeClock


@pytest.fixture
def clock(monkeypatch):
    """
    Fake time for the loops of a test: Timers read time.perf_counter(), each screenshot of a SimDevice moves it on,
    time.sleep() moves it on without waiting. See tests/sim.py.
    """
    fake = FakeClock()
    monkeypatch.setattr(time, 'perf_counter', fake.perf_counter)
    monkeypatch.setattr(time, 'sleep', fake.sleep)
    return fake


@pytest.fixture
def slow_looks(monkeypatch):
    """
    For a test whose loop is a plain list of frames: 0.8 s go by for a Timer each time it is asked, once a look
    """
    from alasio.base.timer import Timer
    reached = Timer.reached

    def look(self):
        if self.started():
            self._start = max(self._start - 0.8, 1e-6)
        return reached(self)

    monkeypatch.setattr(Timer, 'reached', look)


@pytest.fixture(autouse=True)
def no_page_language(monkeypatch):
    """No page of APC was opened: the messages are in the language of the game, whatever this computer has in config/"""
    monkeypatch.setattr('module.config.texts.interface_lang', lambda: '')


@pytest.fixture(autouse=True)
def activity_unread(monkeypatch):
    """quests_call() on a template config: DailyActivity is not read today, its expiry needs the servertime of a task"""
    from module.config.dashboard.dashboard_model import DailyActivity
    monkeypatch.setattr(DailyActivity, 'update', lambda self: None)


@pytest.fixture(autouse=True)
def click_record_of_screenshots(monkeypatch):
    """The device of a screenshot test has no click record: nothing to take out of it, see tests.sim.GuardDevice"""
    from alasio.testing.screenshot_device import ScreenshotDevice
    monkeypatch.setattr(ScreenshotDevice, 'click_record_remove', lambda self, button: 0, raising=False)


@pytest.fixture(autouse=True)
def drag_list_speed(monkeypatch):
    """What a test taught DragList about its device is not for the next one"""
    from alasio.base.timer import Timer

    from module.ui.draggable_list import DragList
    monkeypatch.setattr(DragList, 'slow', Timer(1800))


class EveryFile:
    """Every file was told to be missing before"""

    def __contains__(self, file):
        return True


@pytest.fixture(autouse=True)
def special_kibo_not_searched():
    """The searches of another test were a moment ago"""
    module = sys.modules.get('tasks.kibo.special_catch')
    if module is not None:
        module._SEARCHED.clear()


@pytest.fixture(autouse=True)
def missing_files_told(monkeypatch):
    """A line of a missing file comes once per process: which test gets it would depend on their order"""
    monkeypatch.setattr('module.config.config_file.MISSING_TOLD', EveryFile())


@pytest.fixture(scope='session')
def config_folders(tmp_path_factory):
    """A new path at each next(), made when something is written there"""
    base = tmp_path_factory.mktemp('config')
    return (str(base / str(i)) for i in count())


@pytest.fixture(autouse=True)
def own_config_folder(monkeypatch, config_folders):
    """
    The side files of a config (ConfigFile) that a test does not name a folder for are its own. In the config folder of
    the checkout they were read by the next test, and a live run took one for a file of the player (12-27).
    """
    from alasio.ext import env

    from module.config.config_file import ConfigFile
    checkout, own, init = os.path.join(str(env.PROJECT_ROOT), 'config'), next(config_folders), ConfigFile.__init__

    def moved(self, *args, **kwargs):
        init(self, *args, **kwargs)
        folder, file = os.path.split(self.file)
        if folder == checkout:
            self.file = os.path.join(own, file)

    monkeypatch.setattr(ConfigFile, '__init__', moved)


class MemoryFile:
    """A ConfigFile that is no file"""

    def __init__(self):
        self.data = {}

    def exists(self):
        return bool(self.data)

    def load(self):
        return dict(self.data)

    def save(self, data):
        self.data = dict(data)


@pytest.fixture(autouse=True)
def home_stuck_file(monkeypatch):
    """
    The chores of Home that got stuck (HomeStuck) stay in the test, whatever config it has.

    Returns:
        MemoryFile:
    """
    from tasks.home.stuck import HomeStuck
    file = MemoryFile()
    monkeypatch.setattr(HomeStuck, 'for_config', classmethod(lambda cls, config: cls(file)))
    return file


@pytest.fixture(autouse=True)
def kibo_box_file(monkeypatch):
    """
    What is known of a full 奇波小屋 (KiboBoxFull) stays in the test, whatever config it has. There is room unless the
    test says otherwise: the houses were counted just now, so no task goes to count them

    Returns:
        MemoryFile:
    """
    from tasks.kibo import box_full
    file, counted = MemoryFile(), MemoryFile()
    counted.save({'fill': {'time': int(time.time()), 'occupied': 100, 'capacity': 600}})
    monkeypatch.setattr(box_full.KiboBoxFull, 'for_config', classmethod(lambda cls, config: cls(file)))
    monkeypatch.setattr(box_full, 'ConfigFile', lambda config, name: counted)
    return file


def lost_row(cards=20, rate=100.):
    """Throws for LostCards.add(): so many cards in a row lost at that rate, by default as many as end the day"""
    return [{'result': 'hit_failed', 'rate': rate}] * cards


@pytest.fixture(autouse=True)
def lost_cards_file(monkeypatch):
    """
    The cards lost in a row (LostCards) stay in the test, whatever config it has

    Returns:
        MemoryFile:
    """
    from tasks.kibo.lost_cards import LostCards, lost_limit
    file = MemoryFile()
    monkeypatch.setattr(LostCards, 'for_config', classmethod(
        lambda cls, config: cls(file, limit=lost_limit(config))))
    return file


class PlannerClock:
    """The clock of tasks/map/route/planner.py: stands still, or moves on by `step` with every look at it"""

    def __init__(self):
        self.now = 0.
        self.step = 0.

    def time(self):
        self.now += self.step
        return self.now


@pytest.fixture
def planner_clock(monkeypatch):
    """
    plan_route() refines its tours until a time limit, on a busy machine the same plan came out longer or was refused
    by a test for its seconds. With this clock the limit is never reached: the same plan on every machine.
    """
    from tasks.map.route import planner
    fake = PlannerClock()
    monkeypatch.setattr(planner, 'time', SimpleNamespace(time=fake.time, thread_time=fake.time))
    return fake


@pytest.fixture(scope='session', autouse=True)
def mod_loader():
    """
    The mods are read once per process, from the project folder of that moment. Read them before a test sets another
    folder, else the mod is missing for every test after it.
    """
    from alasio.config.entry.loader import MOD_LOADER
    assert MOD_LOADER.dict_mod


@pytest.fixture(scope='session', autouse=True)
def log_file():
    """
    The log file is opened with the first line, in the project folder of that moment. A test that moved the folder to a
    plain Path failed if no test of its process had logged before it.
    """
    from alasio.logger import logger
    logger.info('Tests')


@pytest.fixture(scope='session', autouse=True)
def result_plate_templates():
    """Every kept frame is checked for a nickname: the templates are loaded before a test moves PROJECT_ROOT"""
    import numpy as np

    from module.base.private import result_plate
    result_plate(np.zeros((720, 1280, 3), dtype=np.uint8))
