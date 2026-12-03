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


class TestSnappingList:
    """
    The activity list (live 12-03): 11 rows of 113 px seen through 425 px, the bar is the track of y 133-541; a drag
    loses ~30 px to the touch slop and the list snaps to a row, so a correction shorter than half a row snaps back
    """
    VIEW = (650, 125, 1000, 550)
    BAR = (1252, 133, 1258, 541)

    def device(self, clock):
        return SimList(clock, view=self.VIEW, rows=11, pitch=113, bar=self.BAR, snap=True, click_limit=12)

    def test_src_threshold_gets_stuck(self, clock):
        # 0.05 is a third of a row: the corrections snap back until the click guard
        device = self.device(clock)
        scroll = Scroll(self.BAR, color=(255, 255, 255), name='SIM_SCROLL', drag_area=(880, 180, 920, 500))
        with pytest.raises(RuntimeError):
            for _ in range(5):
                scroll.next_page(module(device), page=0.7)

    def test_activity_scroll(self, clock):
        from tasks.daily.activity import ACTIVITY_PAGE, ActivityScroll
        device = self.device(clock)
        main = module(device)
        scroll = ActivityScroll(self.BAR, color=(255, 255, 255), name='SIM_SCROLL', drag_area=(880, 180, 920, 500))
        read = set()
        for _ in range(8):
            # Rows read where activity_rows() reads them: the status centre inside ROW_Y_RANGE (150-525)
            read.update(row for row in range(11)
                        if 150 - 125 <= row * 113 + 56 - device.offset <= 525 - 125)
            if scroll.at_bottom(main):
                break
            assert scroll.next_page(main, page=ACTIVITY_PAGE) <= 2
        assert scroll.at_bottom(main) and device.offset == device.max_offset
        assert read == set(range(11)), 'no row skipped between two pages'
        # Back to the top: an end is reached at the end, not a row before it
        scroll.set_top(main)
        assert device.offset == 0
        # Each set that got there left the click record
        assert device.pending == 0 and 'SIM_SCROLL' in device.records_removed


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
