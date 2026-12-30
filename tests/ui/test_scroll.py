import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot_device import ScreenshotDevice

from module.base.base import ModuleBase
from module.config.config import Config
from module.ui.scroll import AdaptiveScroll, Scroll
from tests.sim import SimList

BAR = (1250, 130, 1256, 540)
VIEW = (600, 120, 1000, 560)


def module(device):
    return ModuleBase(Config('template'), device=device)


def capture(name):
    return module(ScreenshotDevice(image_load(f'collection/{name}')))


class TestActivityBar:
    """The scrollbar of the activity list: a white line of 2 px at x 1254-1255, track y 133-541"""

    @pytest.mark.parametrize('name, position, length', [
        ('daily/daily_claimable.webp', 0., 140),
        ('daily/daily_bottom.webp', 1., 140),
        ('daily/weekly_end.webp', 1., 171),
        ('daily/weekly_chest_claimable.webp', 0., 171),
    ])
    def test_position(self, name, position, length):
        main = capture(name)
        for scroll in (Scroll((1252, 133, 1258, 541), color=(255, 255, 255)),
                       AdaptiveScroll((1253, 133, 1257, 541), background=4)):
            assert scroll.cal_position(main) == pytest.approx(position, abs=0.01)
            assert scroll.length == length
            assert scroll.appear(main)
            assert scroll.at_top(main) == (position == 0.)
            assert scroll.at_bottom(main) == (position == 1.)

    def test_no_bar(self):
        # The menu has no bar there: no thumb, position 0, nothing to drag
        main = capture('base/menu.webp')
        scroll = Scroll((1252, 133, 1258, 541), color=(255, 255, 255))
        assert scroll.cal_position(main) == 0.
        assert scroll.length == 0
        assert not scroll.appear(main)
        assert scroll.next_page(main) == 0
        assert main.device.drags == []


class TestScrollDrag:
    """A list of 20 rows of 80 px seen through 440 px, its gauge drawn in BAR; the list is dragged, not the bar"""

    def scroll(self):
        return Scroll(BAR, color=(255, 255, 255), name='SIM_SCROLL', drag_area=VIEW)

    def test_set_top_and_bottom(self, clock):
        device = SimList(clock, view=VIEW, bar=BAR)
        main, scroll = module(device), self.scroll()
        device.offset = device.max_offset
        main.device.screenshot()
        assert scroll.at_bottom(main)
        assert scroll.set_top(main) >= 1
        assert device.offset == 0
        assert scroll.at_top(main)
        # Every drag in the list, the list goes down: the finger goes down
        for p1, p2 in device.drags:
            assert VIEW[0] <= p1[0] <= VIEW[2] and VIEW[1] <= p1[1] <= VIEW[3]
            assert VIEW[0] <= p2[0] <= VIEW[2] and VIEW[1] <= p2[1] <= VIEW[3]
            assert p2[1] > p1[1]
        device.drags.clear()
        assert scroll.set_bottom(main) >= 1
        assert device.offset == device.max_offset
        assert all(p2[1] < p1[1] for p1, p2 in device.drags)

    def test_next_page(self, clock):
        device = SimList(clock, view=VIEW, bar=BAR)
        main, scroll = module(device), self.scroll()
        # 0.8 of a page: the thumb moves by 0.8 of its length
        assert scroll.next_page(main) == 1
        thumb = scroll.length / (scroll.total - scroll.length)
        assert device.position == pytest.approx(0.8 * thumb, abs=scroll.drag_threshold)
        before = device.position
        assert scroll.prev_page(main, page=0.5) == 1
        assert device.position == pytest.approx(before - 0.5 * thumb, abs=scroll.drag_threshold)

    def test_pages_to_the_bottom(self, clock):
        # The SRC loop of a list with a bar (SRC tasks/battle_pass/battle_pass.py:350)
        device = SimList(clock, view=VIEW, bar=BAR)
        main, scroll = module(device), self.scroll()
        scroll.set_top(main)
        seen = set()
        for _ in range(10):
            seen.update(row for row in range(20) if device.row_in_view(row))
            if scroll.at_bottom(main):
                break
            assert scroll.next_page(main)
        assert scroll.at_bottom(main)
        assert seen == set(range(20)), 'no row skipped between two pages'

    def test_swipe_the_bar(self, clock):
        # Without drag_area the bar itself is swiped, as SRC does
        device = SimList(clock, view=VIEW, bar=BAR)
        main = module(device)
        scroll = Scroll(BAR, color=(255, 255, 255), name='SIM_SCROLL')
        main.device.screenshot()
        scroll.cal_position(main)
        scroll.drag(main, 0., 1.)
        (p1, p2), = device.drags
        assert BAR[0] <= p1[0] <= BAR[2] and BAR[0] <= p2[0] <= BAR[2]
        assert p2[1] > p1[1]


class TestActivityList:
    """
    The activity list: rows of 113 px seen through 425 px, 9 of them on the weekly tab, 11 on the daily one. Of a normal
    drag the game drops up to 180 px, of a slow one 10 to 45 (JP 12-29)
    """
    VIEW = (650, 125, 1000, 550)
    BAR = (1252, 133, 1258, 541)

    def device(self, clock, rows=9, **kwargs):
        kwargs = {'slop': 135, 'slow_slop': 25, **kwargs}
        return SimList(clock, view=self.VIEW, rows=rows, pitch=113, bar=self.BAR, click_limit=12, **kwargs)

    def scroll(self):
        from tasks.daily.activity import ActivityScroll
        return ActivityScroll(self.BAR, color=(255, 255, 255), name='SIM_SCROLL', drag_area=(880, 180, 920, 500))

    @pytest.mark.parametrize('rows', [9, 11])
    def test_every_row_is_read(self, clock, rows):
        # Normal drags raised GameTooManyClickError here: of the first page 135 px were lost, and every correction of
        # 113 to 135 px was lost whole (#65)
        from tasks.daily.activity import ACTIVITY_PAGE
        device = self.device(clock, rows=rows)
        main, scroll = module(device), self.scroll()
        read = set()
        for _ in range(8):
            # Rows read where activity_rows() reads them: the status centre inside ROW_Y_RANGE (150-525)
            read.update(row for row in range(rows)
                        if 150 - 125 <= row * 113 + 56 - device.offset <= 525 - 125)
            if scroll.at_bottom(main):
                break
            assert scroll.next_page(main, page=ACTIVITY_PAGE) <= 2 and scroll.reached
        assert scroll.at_bottom(main)
        # The bar is at the bottom from 0.95 on, the last of 11 rows is in view from 0.96 on: one time in twenty it is
        # not read here. activity_sweep() drags once more for it, see TestActivitySweepOnTheBar
        assert read | ({10} if rows == 11 else set()) == set(range(rows)), 'no row skipped between two pages'
        # Back to the top: an end is reached at the end, not a row before it
        scroll.set_top(main)
        assert scroll.reached and scroll.at_top(main)
        # Each set left the click record
        assert device.pending == 0 and 'SIM_SCROLL' in device.records_removed

    def test_a_list_that_does_not_move(self, clock):
        device = self.device(clock, slow_slop=1000, slop=1000)
        main, scroll = module(device), self.scroll()
        for _ in range(6):
            assert scroll.next_page(main) == 3 and not scroll.reached
        device.offset = 200
        main.device.screenshot()
        for go in (scroll.set_top, scroll.set_bottom, scroll.prev_page):
            assert go(main) == 3 and not scroll.reached
        assert device.offset == 200 and device.pending == 0
        # Nothing of it stays for the next one
        device.slow_slop = 25
        assert scroll.set_top(main) and scroll.reached

    def test_a_list_that_snaps_back(self, clock):
        # A bar that never gets within the threshold: a third of a row is asked for, the list stops at rows only
        device = self.device(clock, rows=11, slop=30, slow_slop=None, snap=True)
        main = module(device)
        scroll = Scroll(self.BAR, color=(255, 255, 255), name='SIM_SCROLL', drag_area=(880, 180, 920, 500))
        ends = []
        for _ in range(5):
            assert scroll.next_page(main, page=0.7) <= 6
            ends.append(scroll.reached)
        assert False in ends and device.pending == 0

    def test_a_long_list_is_progress(self, clock):
        # 200 rows: a drag is a pixel or two of the thumb, more drags than the click guard allows in one go
        device = SimList(clock, view=VIEW, bar=BAR, rows=200)
        main, scroll = module(device), Scroll(BAR, color=(255, 255, 255), name='SIM_SCROLL', drag_area=VIEW)
        assert scroll.set_bottom(main) > 12
        assert scroll.reached and device.position > 0.95 and device.pending == 0


class TestAdaptiveScroll:
    def test_thumb_on_a_dark_track(self):
        image = np.full((720, 1280, 3), 60, dtype=np.uint8)
        # A thumb of 3 px, 200 bright, from y 300 to 400 of a track from 100 to 600
        image[300:400, 1101:1104] = 200
        main = module(ScreenshotDevice(image))
        scroll = AdaptiveScroll((1100, 100, 1105, 600), background=5)
        assert scroll.cal_position(main) == pytest.approx(200 / 400, abs=0.01)
        assert scroll.length == 100
        # Not bright enough
        dim = AdaptiveScroll((1100, 100, 1105, 600), parameters={'height': 220})
        assert dim.cal_position(main) == 0. and dim.length == 0

    def test_horizontal(self):
        image = np.full((720, 1280, 3), 30, dtype=np.uint8)
        image[651:653, 400:500] = 255
        main = module(ScreenshotDevice(image))
        scroll = AdaptiveScroll((200, 650, 1000, 654), background=3, is_vertical=False)
        assert scroll.cal_position(main) == pytest.approx(200 / 700, abs=0.01)
        assert scroll.length == 100
