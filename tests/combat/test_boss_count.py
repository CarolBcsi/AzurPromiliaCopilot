"""「本日剩余挑战次数」 on the panel of a boss: how it is read, and how the own count takes it over"""
from datetime import datetime

import cv2
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env

from module.base.server_day import SERVER_TZ
from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.combat import boss_count
from tasks.combat.boss_count import BossCountMixin
from tasks.kibo.farm import BOSS_DAILY_LIMIT, BossDailyRecord
from tasks.map.bigmap.bigmap import BigMap
from tasks.world.keywords import WorldBoss
from tests.sim import SimDevice

# 巨刺凶鸟, the panel in the frame, 森彩灵蝶 and 铁鬃霸主
BIRD, BUTTERFLY, BOAR = (WorldBoss.instances[i] for i in (1001001, 1001004, 1001002))
NOON = datetime(2026, 12, 25, 12, tzinfo=SERVER_TZ).timestamp()
RESET = datetime(2026, 12, 26, 4, tzinfo=SERVER_TZ).timestamp()
# The number on the frame, and a piece of the paper next to it
NUMBER = (1168, 390, 1206, 414)
PAPER = (1108, 390, 1146, 414)


def frame(name):
    return image_load(env.PROJECT_ROOT / f'collection/map/bigmap/{name}.webp')


def counted(text):
    """The panel with another number"""
    image = frame('boss_panel')
    image[NUMBER[1]:NUMBER[3], NUMBER[0]:NUMBER[2]] = image[PAPER[1]:PAPER[3], PAPER[0]:PAPER[2]]
    cv2.putText(image, text, (1171, 410), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (92, 88, 84), 2, cv2.LINE_AA)
    return image


def one_row():
    """A boss with one row of first clear rewards: what stands below the rewards moves up by a row"""
    image = frame('boss_panel')
    image[274:530, 892:1256] = image[368:624, 892:1256].copy()
    return image


class MapDevice(SimDevice):
    """The big map, `panel` opens with the tap on the icon"""

    def __init__(self, panel, clock=None):
        self.map, self.panel, self.opened = frame('open'), panel, False
        super().__init__(clock)

    def render(self):
        return self.panel if self.opened else self.map

    def on_click(self, button):
        self.opened = True


class Map(BossCountMixin, BigMap):
    plane_set = True
    point = (640., 360.)

    def __init__(self, panel):
        super().__init__(config=Config('template', task='KiboCatch'), device=MapDevice(panel))
        self.calls = []

    def bigmap_plane_set(self, plane):
        self.calls.append(('plane', plane))
        return self.plane_set

    def bigmap_goto(self, position, **kwargs):
        self.calls.append(('goto', position))
        return self.point

    def ui_goto_main(self):
        self.calls.append(('main',))


@pytest.fixture(autouse=True)
def kept(monkeypatch):
    frames = []
    monkeypatch.setattr(boss_count, 'save_frame', lambda image, folder, name: frames.append(name) or 'frame.png')
    monkeypatch.setattr(boss_count, 'PANEL_WAIT', 1.)
    return frames


class TestPanel:
    @pytest.mark.parametrize('image, left', [
        (frame('boss_panel'), 5), (one_row(), 5), (counted('0/5'), 0), (counted('3/5'), 3),
        # Not a number of this counter: another limit, more left than there are
        (counted('4/8'), None), (counted('7/5'), None), (counted(''), None),
    ])
    def test_number(self, image, left):
        main = Map(image)
        main.device.set_image(image)
        assert main.boss_count_panel(BIRD) == left

    def test_panel_of_something_else(self):
        main = Map(frame('boss_panel'))
        main.device.set_image(main.device.panel)
        # Another boss: a marker over the icon, or the map moved
        assert main.boss_count_panel(BUTTERFLY) is None
        assert main.boss_count_panel(BOAR) is None

    @pytest.mark.parametrize('name', ['detail', 'detail_cross', 'detail_locked', 'detail_emulator', 'mark', 'open'])
    def test_other_panels(self, name):
        main = Map(frame(name))
        main.device.set_image(main.device.panel)
        assert main.boss_count_panel(BIRD) is None


class TestLook:
    def test_one_tap_on_the_icon(self, kept):
        main = Map(frame('boss_panel'))
        assert main.boss_count_read(BIRD) == 5
        assert main.calls == [('plane', BIRD.plane_id), ('goto', BIRD.position), ('main',)]
        # The icon and nothing else: no 传送, no 追踪
        assert [str(b) for b in main.device.clicks] == ['BIGMAP_BOSS']
        assert 'BIGMAP_BOSS' in main.device.records_removed
        assert not kept

    @pytest.mark.parametrize('name, frames', [('mark', 0), ('open', 0), ('detail', 1)])
    def test_no_panel_of_the_boss(self, kept, name, frames):
        # Not drawn on the map, a tap without a panel, the panel of a teleport: only the last one is worth a picture
        main = Map(frame(name))
        assert main.boss_count_read(BIRD) is None
        assert main.calls[-1] == ('main',) and len(main.device.clicks) == 1
        assert len(kept) == frames

    @pytest.mark.parametrize('plane_set, point', [(False, (640., 360.)), (None, (640., 360.)), (True, None)])
    def test_no_way_to_the_boss_on_the_map(self, plane_set, point):
        main = Map(frame('boss_panel'))
        main.plane_set, main.point = plane_set, point
        assert main.boss_count_read(BIRD) is None
        assert not main.device.clicks and main.calls[-1] == ('main',)

    def test_a_number_seen_once_does_not_count(self, monkeypatch):
        main = Map(frame('boss_panel'))
        reads = [None, 0, 5, None, 5, 5]
        monkeypatch.setattr(main, 'boss_count_panel', lambda boss: reads.pop(0))
        assert main.boss_count_read(BIRD) == 5
        assert not reads


class TestOwnCount:
    @pytest.fixture
    def record(self, tmp_path):
        return BossDailyRecord(ConfigFile('apc', 'boss_daily', folder=str(tmp_path)), now=NOON)

    @staticmethod
    def asked(*reads):
        main = Map(frame('boss_panel'))
        main.looks = []
        reads = list(reads)
        main.boss_count_read = lambda boss: main.looks.append(boss.id) or reads.pop(0)
        return main

    @pytest.mark.parametrize('own, read', [(0, 0), (0, 3), (2, 5), (2, 3), (4, 0)])
    def test_the_game_wins(self, tmp_path, record, own, read):
        record.add(BIRD.id, own, now=NOON)
        assert self.asked(read).boss_left_today(BIRD, record, now=NOON) == read
        assert record.remaining(BIRD.id, now=NOON) == read
        if own != BOSS_DAILY_LIMIT - read:
            saved = BossDailyRecord(ConfigFile('apc', 'boss_daily', folder=str(tmp_path)), now=NOON)
            assert saved.remaining(BIRD.id, now=NOON) == read

    def test_not_readable(self, record):
        record.add(BIRD.id, 2, now=NOON)
        main = self.asked(None, 1)
        assert main.boss_left_today(BIRD, record, now=NOON) == 3
        # Not once more in this run, another boss is still looked at
        assert main.boss_left_today(BIRD, record, now=NOON) == 3
        assert main.boss_left_today(BUTTERFLY, record, now=NOON) == 1
        assert main.looks == [BIRD.id, BUTTERFLY.id]
        assert record.counts == {BIRD.id: 2, BUTTERFLY.id: 4}
        assert not BossCountMixin._boss_count_unread

    def test_nothing_left_needs_no_look(self, record):
        record.add(BIRD.id, BOSS_DAILY_LIMIT, now=NOON)
        main = self.asked()
        assert main.boss_left_today(BIRD, record, now=NOON) == 0
        assert not main.looks

    def test_the_day_of_the_look(self, record):
        # Read at 03:59, saved after 04:00: the 0 of yesterday says nothing about today
        assert self.asked(0).boss_left_today(BIRD, record, now=RESET - 60) == 0
        assert record.remaining(BIRD.id, now=RESET + 1) == BOSS_DAILY_LIMIT

    def test_a_clock_that_is_ahead(self, record):
        # 04:00 on this computer, the game may still show the count of yesterday
        main = self.asked(0)
        assert main.boss_left_today(BIRD, record, now=RESET + 60) == BOSS_DAILY_LIMIT
        assert not main.looks
        assert main.boss_left_today(BIRD, record, now=RESET + 660) == 0
