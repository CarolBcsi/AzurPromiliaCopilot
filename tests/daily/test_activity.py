import random

import numpy as np
import pytest
from alasio.testing.screenshot import image

from assets.daily.asset import ACTIVITY_DAILY_ON, ACTIVITY_WEEKLY_ON
from module.config.config import Config
from tasks.base.page import page_activity
from tasks.daily.activity import ACTIVITY_SCROLL, ACTIVITY_TAB, ActivityUI, QuestRow
from tasks.daily.daily_quest import DailyQuest
from tasks.daily.keywords import ActivityQuest
from tests.sim import SimList


class TestActivityPage:
    @image('daily/daily_claimable.webp')
    def test_daily(self, main: DailyQuest):
        assert main.ui_get_current_page() == page_activity
        assert ACTIVITY_TAB.get(main) == 'daily'
        assert main.appear(ACTIVITY_DAILY_ON)
        assert not main.appear(ACTIVITY_WEEKLY_ON)

    @image('daily/weekly_chest_claimable.webp')
    def test_weekly(self, main: DailyQuest):
        assert main.ui_get_current_page() == page_activity
        assert ACTIVITY_TAB.get(main) == 'weekly'

    @image('base/menu.webp')
    def test_menu_is_not_activity(self, main: DailyQuest):
        assert not main.ui_page_appear(page_activity)


class TestActivityRows:
    @image('daily/daily_claimable.webp')
    def test_claimable_row(self, main: DailyQuest):
        assert main.activity_points() == 100
        rows = main.activity_rows()
        assert [row.state for row in rows] == ['claimable', 'in_progress', 'in_progress', 'in_progress']
        assert rows[0].title == '提升1次角色等级'
        assert (rows[0].current, rows[0].total) == (1, 1)
        assert rows[3].title == '星结1只奇波'
        assert rows[0].quest.cn == '提升1次角色等级'
        assert rows[0].quest.target == rows[0].total
        # The claim button of the first row
        x1, y1, x2, y2 = rows[0].button.button
        assert y1 < 182 < y2
        assert main.is_list_top()
        assert not main.is_list_bottom()

    @image('daily/daily_bottom.webp')
    def test_claimed_rows(self, main: DailyQuest):
        rows = main.activity_rows()
        assert [row.title for row in rows] == [
            '消耗200点原初之流', '累计击败30个敌人', '进行1次家园制造/烹饪', '击败或星结1只头目或特异体奇波']
        assert all(row.state == 'claimed' for row in rows)
        assert (rows[0].current, rows[0].total) == (200, 200)
        assert main.is_list_bottom()
        assert not main.is_list_top()

    @image('daily/weekly_end.webp')
    def test_weekly_progress(self, main: DailyQuest):
        assert main.activity_points() == 40
        rows = main.activity_rows()
        assert [row.state for row in rows] == ['goto', 'goto', 'claimed', 'claimed']
        # "2/3" was read as "213" in a wider crop
        assert (rows[1].title, rows[1].current, rows[1].total) == ('完成3次危机讨伐', 2, 3)
        assert rows[1].quest.tab == 'weekly'
        rows = main.activity_rows(tab='weekly')
        assert all(row.quest is not None and row.quest.tab == 'weekly' for row in rows)
        assert main.is_list_bottom()


class TestActivityScroll:
    @image('daily/daily_claimable.webp')
    def test_top(self, main: DailyQuest):
        assert ACTIVITY_SCROLL.cal_position(main) == 0
        # Already at the top: no drag, no wait
        assert main.activity_list_top()
        assert main.device.drags == []

    @image('daily/daily_bottom.webp')
    def test_bottom(self, main: DailyQuest):
        assert ACTIVITY_SCROLL.cal_position(main) > 0.99
        # Nothing below: no drag
        assert not main.activity_list_scroll('down')
        assert main.device.drags == []


class _List(ActivityUI):
    """The daily list as the sweep sees it: pages of quest ids, the bar is at the bottom from the last but one on"""

    def __init__(self, *pages):
        self.pages, self.page, self.drags = pages, 0, 0

    def loop(self, *args, **kwargs):
        return iter(range(50))

    def activity_list_top(self):
        self.page = 0
        return True

    def activity_rows(self, ocr=True, tab=None):
        return [QuestRow('', 1, 1, 'claimed', button=None, quest=quest) for quest in ActivityQuest.all()
                if quest.tab == tab and quest.id in self.pages[self.page]]

    def is_list_bottom(self):
        return self.page >= len(self.pages) - 2

    def activity_list_scroll(self, direction):
        self.page += 1
        return True

    def activity_list_last(self):
        self.drags += 1
        self.page = min(self.page + 1, len(self.pages) - 1)


class TestActivitySweep:
    def test_last_row_under_the_view(self):
        # CN 12-25 04:28: the bar stood at 0.96 and 击败或星结1只头目 1/1 was not read
        ui = _List({1, 2, 3, 4}, {5, 6, 7, 8}, {8, 9, 10}, {9, 10, 11})
        assert {row.quest.id for row in ui.activity_sweep('daily')} == set(range(1, 12)) and ui.drags == 1

    def test_no_drag_with_every_quest_read(self):
        ui = _List({1, 2, 3, 4}, {5, 6, 7, 8}, {8, 9, 10, 11}, set())
        assert len(ui.activity_sweep('daily')) == 11 and ui.drags == 0

    def test_a_quest_that_is_not_there(self):
        ui = _List({1, 2, 3, 4}, {5, 6, 7}, {9, 10, 11})
        assert len(ui.activity_sweep('daily')) == 10 and ui.drags == 1

    @image('daily/daily_bottom.webp')
    def test_the_drag(self, main: DailyQuest, monkeypatch):
        monkeypatch.setattr(main, 'wait_until_stable', lambda area: None)
        main.activity_list_last()
        # The finger goes up, by more than a row
        (start, end), = [drag[:2] for drag in main.device.drags]
        assert start[1] - end[1] > 113


class _Page(ActivityUI):
    """The weekly tab over a list that is dragged, its rows by the offset; a claimed row goes to the bottom"""

    def __init__(self, device, claimable=(), tab='weekly'):
        super().__init__(Config('template'), device=device)
        self.order = [quest for quest in ActivityQuest.all() if quest.tab == tab]
        self.claimable, self.claimed = set(claimable), []

    def activity_rows(self, ocr=True, tab=None):
        rows = []
        for index, quest in enumerate(self.order):
            y = 125 + index * 113 + 56 - self.device.offset
            if 150 <= y <= 525:
                state = 'claimable' if quest.id in self.claimable else 'claimed' if quest in self.claimed else 'goto'
                rows.append(QuestRow(quest.cn, 1, 1, state, button=None, quest=quest))
        return rows

    def activity_claim_row(self, row):
        self.claimable.discard(row.quest.id)
        self.claimed.append(row.quest)
        self.order.remove(row.quest)
        self.order.append(row.quest)


class TestActivitySweepOnTheBar:
    @pytest.mark.parametrize('tab, rows', [('daily', 11), ('weekly', 9)])
    def test_every_row_is_read(self, clock, monkeypatch, tab, rows):
        # Many passes: where the list stops depends on the lengths of the drags, one time in twenty the daily one is at
        # the bottom by its bar with the last row still under the view (CI 12-30)
        rng = random.Random(1)
        monkeypatch.setattr('module.ui.scroll.random', rng)
        np.random.seed(1)
        lasts = []
        monkeypatch.setattr(_Page, 'activity_list_last', lambda page: lasts.append(page.device.offset)
                            or ActivityUI.activity_list_last(page))
        monkeypatch.setattr(_Page, 'wait_until_stable', lambda page, area: page.device.screenshot())
        for _ in range(100):
            device = SimList(clock, view=(650, 125, 1000, 550), rows=rows, pitch=113, bar=(1252, 133, 1258, 541),
                             click_limit=12, slop=135, slow_slop=rng.randint(10, 45))
            page = _Page(device, tab=tab)
            assert len(page.order) == rows and len(page.activity_sweep(tab)) == rows
        # The passes had the case in them; on the weekly tab the last row is in view before the bar is at the bottom
        assert bool(lasts) == (tab == 'daily')


class TestListThatDoesNotMove:
    """#65: the list was dragged until GameTooManyClickError"""

    def page(self, clock, claimable=(), **kwargs):
        kwargs = {'slop': 135, 'slow_slop': 25, **kwargs}
        return _Page(SimList(clock, view=(650, 125, 1000, 550), rows=9, pitch=113, bar=(1252, 133, 1258, 541),
                             click_limit=12, **kwargs), claimable=claimable)

    def test_short_drags_lost(self, clock):
        page = self.page(clock, {1001, 1002, 1005})
        rows = page.activity_sweep('weekly')
        assert len(rows) == 9 and not page.claimable
        assert {row.quest.id for row in rows if row.state == 'claimed'} == {1001, 1002, 1005}

    @pytest.mark.parametrize('lost', [130, 150, 190])
    def test_slow_drags_lose_as_much(self, clock, lost):
        # The official cloud game, CN 12-29: 120 to 190 px of a page were lost and every correction of 117 to 141 px,
        # twelve in a row. The next page is a long drag again and goes on from there
        page = self.page(clock, {1001, 1005}, slop=lost, slow_slop=lost)
        rows = page.activity_sweep('weekly')
        assert len(rows) == 9 and not page.claimable and page.is_list_bottom()

    @pytest.mark.parametrize('offset', [0, 300])
    def test_claims_what_is_in_view(self, clock, offset):
        page = self.page(clock, slow_slop=1000)
        page.device.offset = offset
        page.device.screenshot()
        view = [row.quest.id for row in page.activity_rows()]
        page.claimable = set(view[:2])
        rows = page.activity_sweep('weekly')
        assert not page.claimable
        read = {row.quest.id: row.state for row in rows}
        # The two claimed ones, and all that were in view before or after
        assert set(view) <= set(read) and [read[quest] for quest in view[:2]] == ['claimed'] * 2
        assert len(page.device.drags) <= 6
        # Not taken for the end of the list, nor for its top
        assert not page.is_list_bottom() and page.activity_list_top() == (offset == 0)
        assert not page.activity_list_scroll('down')

    def test_stops_on_the_way(self, clock):
        # One drag got half a page: go on from there, then the list takes no more
        page = self.page(clock)
        moves = iter([25])
        drag = page.device.on_drag

        def on_drag(p1, p2):
            page.device.slow_slop = next(moves, 1000)
            drag(p1, p2)
        page.device.on_drag = on_drag
        rows = page.activity_sweep('weekly')
        assert 3 < len(rows) < 9 and page.device.offset

    def test_springs_back_from_the_end(self, clock):
        # At 0.97 under the drag and at 0.93 once it stands still: not its end, and no reason to drag for ever
        page = self.page(clock)
        device = page.device
        limit = int(device.max_offset * 0.93)
        drag = device.on_drag

        def on_drag(p1, p2):
            assert len(device.drags) < 20, 'dragged for ever'
            drag(p1, p2)
            device.offset = min(device.offset, int(device.max_offset * 0.97))
        device.on_drag = on_drag

        def settle(area):
            device.offset = min(device.offset, limit)
            device.screenshot()
        page.wait_until_stable = settle
        # The last row is cut there
        assert len(page.activity_sweep('weekly')) == 8
        assert len(device.drags) <= 5

    def test_open_first_and_claimed_later(self, clock):
        # Read as open on the way down, claimable in the next view: it is claimed in the end, the list stays down there
        page = self.page(clock)
        both = page.order[3]
        read = page.activity_rows
        views = []

        def activity_rows(ocr=True, tab=None):
            views.append(page.device.offset)
            if page.device.offset and both not in page.claimed:
                page.claimable.add(both.id)
                page.device.slow_slop = 1000
            return read(ocr=ocr, tab=tab)
        page.activity_rows = activity_rows
        rows = {row.quest.id: row.state for row in page.activity_sweep('weekly')}
        assert views[0] == 0 and both in page.claimed
        assert rows[both.id] == 'claimed'

    def test_chest_quest_not_found(self, clock):
        from tasks.chest.chest import WEEKLY_QUEST, Chest
        page = self.page(clock, slow_slop=1000)
        page.order.sort(key=lambda quest: quest.id == WEEKLY_QUEST)
        page.activity_tab_set = lambda tab: None
        assert Chest.chest_weekly_progress(page) == (0, 0)
        assert len(page.device.drags) == 3

    @pytest.mark.parametrize('there', [True, False])
    def test_chest_quest_under_the_view(self, clock, there):
        # Claimed it is the last row. The bar is at the bottom 2 px of the list after that row comes into view, here a
        # little before it
        from tasks.chest.chest import WEEKLY_QUEST, Chest
        page = self.page(clock)
        page.order.sort(key=lambda quest: quest.id == WEEKLY_QUEST)
        page.activity_tab_set = lambda tab: None
        device, drag, read = page.device, page.device.on_drag, page.activity_rows
        stops = []

        def on_drag(p1, p2):
            drag(p1, p2)
            if device.offset > 565 and not stops:
                stops.append(device.offset)
                device.offset = 565
        device.on_drag = on_drag
        page.activity_rows = lambda ocr=True, tab=None: [
            row for row in read(ocr=ocr, tab=tab) if row.quest.id != WEEKLY_QUEST or there and device.offset > 580]
        assert Chest.chest_weekly_progress(page) == ((1, 1) if there else (0, 0))
        # Once, a quest that is not there is no reason to drag on
        assert stops and device.offset == device.max_offset and len(device.drags) <= 5


class TestActivityChest:
    @image('daily/weekly_chest_claimable.webp')
    def test_claimable_chest(self, main: DailyQuest):
        assert main.activity_points() == 60
        chest = main.activity_claimable_chest(60)
        assert chest is not None
        assert chest.name == 'ACTIVITY_CHEST_60'
        # Chests above the points are never clicked
        assert main.activity_claimable_chest(40) is None

    @image('daily/daily_claimable.webp')
    def test_all_chests_opened(self, main: DailyQuest):
        assert main.activity_claimable_chest(100) is None


def test_parse_progress():
    from tasks.daily.activity import parse_progress
    assert parse_progress('440/1000', 1000) == (440, 1000)
    # The slash read as "1"
    assert parse_progress('213', 3) == (2, 3)
    assert parse_progress('10110', 10) == (10, 10)
    # Unknown quest, no repair
    assert parse_progress('213', 0) == (0, 0)


class TestRowsJP:
    @image('daily/jp_rows.webp')
    def test_row_buttons(self, main: DailyQuest):
        from assets.daily.asset import ROW_CLAIM, ROW_CLAIMED, ROW_GOTO
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert len(main.match_multi(ROW_CLAIM, search=None)) == 1
            assert len(main.match_multi(ROW_GOTO, search=None)) == 1
            assert len(main.match_multi(ROW_CLAIMED, search=None)) == 1
        finally:
            set_game_lang('cn')

    @image('daily/jp_daily_goto.webp')
    def test_blue_goto(self, main: DailyQuest):
        # 向かう is yellow on the weekly tab and blue on the daily one: three daily quests were never read (JP 12-29)
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            rows = main.activity_rows(tab='daily')
        finally:
            set_game_lang('cn')
        assert [row.state for row in rows] == ['claimable', 'goto', 'in_progress', 'in_progress']
        assert (rows[1].current, rows[1].total) == (0, 200)
        assert rows[1].quest is not None and rows[1].quest.tab == 'daily'
