from datetime import date

import numpy as np
import pytest
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotDevice

from module.config.config import Config
from module.exception import GameStuckError
from module.ocr.ocr import BoxedResult
from tasks.combat import stage_route, tiers
from tasks.combat.tiers import TierMemory
from tasks.base.page import page_crisis
from tasks.crisis.crisis import ROMAN, ROWS_END, TIER_CLICKS, Crisis
from tasks.crisis.key_record import KeyRecord
from tasks.crisis.keywords import CrisisStage
from tests.sim import GuardDevice, SimDevice


class TestCrisis:
    @image('crisis/catalog_tier3.webp')
    def test_tier3(self, main: Crisis):
        assert main.ui_page_appear(page_crisis)
        assert main.crisis_tier_selected() == 'III'
        assert 'II' in main.crisis_tiers()
        main.crisis_stage = CrisisStage.find('CrisisStage_10302')
        # One frame: the list stands still
        main.crisis_rows_still = True
        assert main.crisis_stage_set(main.crisis_stage)
        assert main.ticket_get() == 10
        assert not main.combat_won_before

    @image('crisis/catalog.webp')
    def test_tier2(self, main: Crisis):
        assert main.crisis_tier_selected() == 'II'
        main.crisis_stage = CrisisStage.find('CrisisStage_10201')
        assert main.ticket_get() == 8

    @image('crisis/jp_catalog.webp')
    def test_long_title(self, main: Crisis):
        # まともな獲物 in the place of the last characters of the longest JP names, 13 of them
        frame = main.device.image
        title = frame[88:140, 815:1010].copy()
        frame[86:145, 815:1195] = np.median(title, axis=(0, 1))
        frame[103:155, 990:1185] = title
        assert main.crisis_card(5) == CrisisStage.find('CrisisStage_10501')


def test_normalize_tier():
    from tasks.crisis.crisis import normalize_tier
    # VI was not in the list: the column said VI and no tier was selected (12-21 05:36)
    for text, tier in (('VI', 'VI'), ('Ⅵ', 'VI'), ('V', 'V'), ('Ⅳ', 'IV'), ('1', 'I'), ('l', 'I'), ('Ⅱ', 'II'),
                       ('1I', 'II'), ('L V.70', ''), ('', '')):
        assert normalize_tier(text) == tier, text


class Column(SimDevice):
    """The tier column of the frame, a drag moves nothing: two tiers are open, the others show a lock"""

    def render(self):
        return self.frame


def test_top(clock):
    import os

    from alasio.base.image.imfile import image_load
    Column.frame = image_load(os.path.join(os.path.dirname(__file__), '../../collection/crisis/catalog_tier3.webp'))
    device = Column(clock)
    assert Crisis(Config('template'), device=device).crisis_top() == 3
    assert len(device.drags) == 2
    # No click on a lock
    assert device.clicks == []


def test_rows(clock):
    """A stage without its first clear has a grey disc, a cleared one its grade"""
    import os

    from alasio.base.image.imfile import image_load
    frame = image_load(os.path.join(os.path.dirname(__file__), '../../collection/crisis/catalog_tier3.webp'))
    device = type('Still', (SimDevice,), {'render': lambda self: frame})(clock)
    rows = Crisis(Config('template'), device=device).crisis_rows(3)
    assert [(stage.cn, done) for stage, done in rows.items()] == [
        ('顺路帮个忙', False), ('猪王争霸', False), ('好机会', False), ('我踩错地方了', False), ('迷幻之舞', True)]


@pytest.mark.parametrize('column,tiers', [
    # 12-22 23:00, V selected: the dots between III and IV were clicked for I
    ([('II', 132), ('Ⅲ', 229), ('1', 275), ('IV', 326), ('V', 415), ('VI', 520)],
     {'II': 132, 'III': 229, 'IV': 326, 'V': 415, 'VI': 520}),
    ([('I', 155), ('II', 252), ('1', 301), ('Ⅲ', 349), ('IV', 446), ('V', 546)],
     {'I': 155, 'II': 252, 'III': 349, 'IV': 446, 'V': 546}),
    ([('I', 155), ('II', 252), ('Ⅲ', 349), ('V', 446), ('IV', 446), ('V', 546)],
     {'I': 155, 'II': 252, 'III': 349, 'IV': 446, 'V': 546}),
    ([('LV.20', 180), ('中', 300)], {}),
])
def test_tiers_read(monkeypatch, clock, column, tiers):
    class ColumnOcr:
        def __init__(self, area, name=''):
            pass

        def detect_and_ocr(self, image):
            return [BoxedResult((30, y - 20, 88, y + 20), text, 0.9) for text, y in column]
    monkeypatch.setattr('tasks.crisis.crisis.Ocr', ColumnOcr)
    read = Crisis(Config('template'), device=SimDevice(clock)).crisis_tiers()
    assert {tier: result.center[1] for tier, result in read.items()} == tiers


class StageList(SimDevice):
    """The ten stages of tier V, eight are shown, each drawn as a dark mark of its own width"""
    start = 0
    # Rows a drag moves the list by
    step = 4
    selected = None
    # Rows too light to be found
    faint = ()

    def render(self):
        image = np.full((720, 1280, 3), 240, dtype=np.uint8)
        for i in range(8):
            if self.start + i in self.faint:
                continue
            image[165 + 60 * i:180 + 60 * i, 200:290] = 40
            image[172 + 60 * i, 200] = self.start + i
        return image

    def on_drag(self, p1, p2):
        step = self.step if p2[1] < p1[1] else -self.step
        self.start = min(max(self.start + step, 0), 2)

    def on_click(self, button):
        self.selected = self.start + (button.area[1] - 140) // 60


class TestStageList:
    @pytest.fixture
    def main(self, clock, monkeypatch):
        stages = sorted([stage for stage in CrisisStage.all() if stage.difficulty == 5 and stage.kind == 'regular'],
                        key=lambda stage: stage.id)
        main = Crisis(Config('template'), device=StageList(clock))
        device = main.device

        main.reads = 0

        class ListOcr:
            def __init__(self, area, name=''):
                pass

            def ocr_multi_lines(self, images):
                main.reads += 1
                # The number of the stage is the darkness of the first pixel of its mark
                return [(stages[int(image[13, 10, 0])].cn + '……', 0.9) for image in images]

            def detect_and_ocr(self, image):
                if device.selected is None:
                    return []
                return [BoxedResult((800, 90, 1000, 120), stages[device.selected].cn, 0.9)]
        monkeypatch.setattr('tasks.crisis.crisis.Ocr', ListOcr)
        main.stages = stages
        return main

    @pytest.mark.parametrize('step', [1, 4])
    def test_all_read(self, main, step):
        main.device.step = step
        assert list(main.crisis_rows(5)) == main.stages
        # Back at the start of the list
        assert main.device.start == 0

    def test_missing_is_named(self, main, monkeypatch):
        """A stage that is not found is never silent, and the last row ends the search"""
        warnings = []
        monkeypatch.setattr('tasks.crisis.crisis.logger.warning', lambda text: warnings.append(text))
        lost = main.stages[4]
        main.stages[4] = main.stages[3]
        assert lost not in main.crisis_rows(5)
        assert warnings == [f"Crisis stages of V: read 9 of 10, missing ['{lost.cn.strip()}']"]
        # Two that move nothing are the end, and all of them back
        assert len(main.device.drags) == 6

    @pytest.mark.parametrize('lost', [0, 1])
    def test_one_drag_is_lost(self, main, lost):
        # One drag that moved nothing was taken for the end of the list
        main.device.step = 1
        drag, count = main.device.on_drag, []

        def on_drag(p1, p2):
            count.append(main.device.slow)
            if len(count) - 1 != lost:
                drag(p1, p2)
        main.device.on_drag = on_drag
        assert list(main.crisis_rows(5)) == main.stages and all(count)
        count.clear()
        main.device.start, main.crisis_places = 0, {}
        assert main.crisis_stage_set(main.stages[9])

    def test_two_rows_not_found(self, main):
        # 12-29: the two surprise rows at the top were not found, six rows were taken for a list that ends there
        main.device.faint = (0, 1)
        assert list(main.crisis_rows(5)) == main.stages[2:]

    @pytest.mark.parametrize('start', [0, 1, 2])
    def test_top_of_the_list(self, main, start):
        main.device.start, main.crisis_places = start, {'old': None}
        main.crisis_rows_top()
        assert main.device.start == 0 and not main.crisis_rows_still and not main.crisis_places

    def test_searches_are_not_one_drag_for_ever(self, main, clock):
        # Two stages that are not found, then the whole list is read: no GameTooManyClickError
        class Guarded(GuardDevice, StageList):
            pass

        main.device = Guarded(clock)
        for ident in ('CrisisStage_10401', 'CrisisStage_10402'):
            assert not main.crisis_stage_set(CrisisStage.find(ident))
            main.crisis_rows_top()
        main.crisis_rows(5)

    def test_tiers_with_a_missing_row(self, main, clock):
        # Six drags for each tier with a row that is not read, a tier click between them
        class Guarded(GuardDevice, StageList):
            pass

        main.device = Guarded(clock)
        main.stages[4] = main.stages[3]
        for _ in range(3):
            assert len(main.crisis_rows(5)) == 9
        assert len(main.device.drags) == 18

    def test_not_in_the_list(self, main):
        stage = CrisisStage.find('CrisisStage_10401')
        assert not main.crisis_stage_set(stage)
        assert main.device.clicks == []
        assert len(main.device.drags) <= 6

    @pytest.mark.parametrize('index', [0, 2, 7, 9])
    @pytest.mark.parametrize('start', [0, 2])
    def test_select(self, main, index, start):
        main.device.start = start
        assert main.crisis_stage_set(main.stages[index])
        assert main.device.selected == index

    @pytest.mark.parametrize('index,reads,drags', [(0, 0, 0), (7, 0, 0), (9, 2, 1)])
    def test_select_after_reading(self, main, index, reads, drags):
        """12-23: 13 to 27 s for a stage, the rows just read were read again"""
        main.crisis_rows(5)
        main.reads = 0
        main.device.drags.clear()
        assert main.crisis_stage_set(main.stages[index])
        assert main.device.selected == index
        assert (main.reads, len(main.device.drags), len(main.device.clicks)) == (reads, drags, 1)

    @pytest.mark.parametrize('read', [False, True])
    @pytest.mark.parametrize('selected', [False, True])
    @pytest.mark.parametrize('won', [False, True])
    def test_won_before(self, main, monkeypatch, read, selected, won):
        """The grade in the disc of its row, also when it is selected already and no click goes to the row"""
        render = main.device.render

        def graded():
            image = render()
            # Every other row shows the opposite
            for i in range(8):
                image[165 + 60 * i:180 + 60 * i, 160:184] = (60, 90, 220) if (i == 2) == won else 150
            return image
        monkeypatch.setattr(main.device, 'render', graded)
        if selected:
            main.device.selected = 2
        if read:
            assert main.crisis_rows(5)[main.stages[2]] == won
        assert main.crisis_stage_set(main.stages[2])
        assert main.combat_won_before == won
        assert len(main.device.clicks) == (not selected)

    def test_won_before_of_a_list_that_moved(self, main):
        """The row remembered for a stage that is selected already shows another one by now"""
        render = main.device.render

        def graded():
            image = render()
            # Every stage was won but the third one
            for i in range(8):
                image[165 + 60 * i:180 + 60 * i, 160:184] = 150 if main.device.start + i == 2 else (60, 90, 220)
            return image
        main.device.render = graded
        main.crisis_rows(5)
        main.device.selected, main.device.start = 2, 1
        main.device.screenshot()
        assert main.crisis_stage_set(main.stages[2])
        assert not main.combat_won_before and not main.device.clicks

    def test_select_above(self, main):
        """The numbers of the rows tell the direction, not to the end of the list first"""
        main.device.start = 2
        assert main.crisis_stage_set(main.stages[0])
        assert len(main.device.drags) == 1

    def test_place_is_wrong(self, main):
        """A remembered row that selects another stage: the rows are read again"""
        main.crisis_rows(5)
        main.crisis_places = {main.stages[0]: main.crisis_places[main.stages[3]]}
        assert main.crisis_stage_set(main.stages[0])
        assert main.device.selected == 0
        assert len(main.device.clicks) == 2

    def test_list_of_the_tier_before(self, main):
        """The tier is selected while the list still shows the stages of the last one"""
        stages = main.stages[:]
        main.stages[:] = sorted([stage for stage in CrisisStage.all() if stage.difficulty == 6
                                 and stage.kind == 'regular'], key=lambda stage: stage.id)
        read = main.crisis_rows_read

        def late():
            rows = read()
            main.stages[:] = stages
            return rows
        main.crisis_rows_read = late
        assert list(main.crisis_rows(5)) == stages


def test_exclamation_marks():
    from tasks.crisis.crisis import normalize_name
    assert normalize_name('锤子啊！！！') == normalize_name('锤子啊!!!…')


class TierColumn(SimDevice):
    """The column at its top shows I to V, at its end II to VI, 97 px apart. The first screens are a page that opens."""
    opening = 0
    top = False
    selected = 'VI'
    dead = False

    def on_click(self, button):
        if not self.dead:
            self.selected = button.name.split('_')[-1]

    def on_drag(self, p1, p2):
        self.top = p2[1] > p1[1]


class ColumnCrisis(Crisis):
    def places(self):
        first = 1 if self.device.top else 2
        return {ROMAN[first + i]: (155 if self.device.top else 132) + 97 * i for i in range(5)}

    reads = 0

    def crisis_tiers(self):
        self.reads += 1
        if self.device.opening > 0:
            self.device.opening -= 1
            return {}
        return {tier: BoxedResult((30, y - 20, 88, y + 20), tier, 0.9) for tier, y in self.places().items()}

    def crisis_tier_selected(self, tiers=None):
        # The badge is behind the dark corner at the end of the page
        y = self.places().get(self.device.selected)
        return self.device.selected if y is not None and y < 530 and not self.device.opening else None


class TestTierSet:
    def make(self, clock, **state):
        device = TierColumn(clock)
        for key, value in state.items():
            setattr(device, key, value)
        return ColumnCrisis(Config('template'), device=device)

    def test_page_opening(self, clock):
        """12-22: a drag on the page that was not there yet moved the column to its top"""
        main = self.make(clock, opening=3)
        assert main.crisis_tier_set('V')
        assert main.device.drags == []
        assert [button.name for button in main.device.clicks] == ['CRISIS_TIER_V']

    def test_bottom_of_the_page(self, clock):
        """12-22: V was clicked 15 times, that it was selected could not be seen"""
        main = self.make(clock, top=True, selected='I')
        assert main.crisis_tier_set('V')
        assert not main.device.top
        assert len(main.device.clicks) == 1

    @pytest.mark.parametrize('tier', ROMAN[1:])
    @pytest.mark.parametrize('top', [True, False])
    def test_every_tier(self, clock, tier, top):
        main = self.make(clock, top=top, selected='III')
        assert main.crisis_tier_set(tier)
        assert main.device.selected == tier

    def test_read_once(self, clock):
        """12-23: 6 to 8 s for a tier, most of it three readings of the column"""
        main = self.make(clock)
        for tier in ('II', 'V', 'V', 'III'):
            assert main.crisis_tier_set(tier)
            assert main.device.selected == tier
        assert main.reads == 1
        assert len(main.device.clicks) == 3

    def test_column_moved(self, clock):
        """A badge between the places that were read is no tier"""
        from alasio.base.image.imfile import image_load

        from module.base.button import get_button
        from assets.crisis.page.asset import CRISIS_TIER_SELECTED
        import os
        main = Crisis(Config('template'), device=ScreenshotDevice(image_load(
            os.path.join(os.path.dirname(__file__), '../../collection/crisis/catalog_tier3.webp'))))
        assert main.crisis_tier_selected() == 'III'
        y = get_button(CRISIS_TIER_SELECTED).area[1] - 26
        for shift, selected in ((0, 'III'), (23, None), (40, None)):
            tiers = {tier: BoxedResult((30, y + shift + 97 * i - 20, 88, y + shift + 97 * i + 20), tier, 0.9)
                     for i, tier in enumerate(('III', 'IV'))}
            assert main.crisis_tier_selected(tiers) == selected

    def test_dead_button(self, clock):
        main = self.make(clock, dead=True)
        assert not main.crisis_tier_set('IV')
        assert len(main.device.clicks) == TIER_CLICKS
        # They do not count for a later button
        assert main.device.records_removed == ['CRISIS_TIER_IV']


class StubCrisis(Crisis):
    """`rows` of {tier: {stage: cleared}}, tiers above `unlocked` are not on the column, those from `lose` are lost"""

    def __init__(self, rows, keys=5, surprise=0, unlocked=6, lose=9):
        super().__init__(Config('template', task='Crisis'), device=ScreenshotDevice(
            np.zeros((720, 1280, 3), dtype=np.uint8)))
        self.rows = {tier: {CrisisStage.find(f'CrisisStage_{ident}'): done for ident, done in row.items()}
                     for tier, row in rows.items()}
        self.keys = {411: keys, 412: surprise}
        self.unlocked, self.lose = unlocked, lose
        self.tops = 0
        # Surprise stages with the grade S
        self.best = ()
        self.runs = []
        self.delays = []
        self.config.task_delay = lambda **kwargs: self.delays.append(kwargs)

    def combat_leftover(self, skip_first_screenshot=True):
        return False

    def ui_ensure(self, destination, skip_first_screenshot=True):
        pass

    def combat_call_quests(self):
        pass

    def ticket_get(self, where='top', currency=None, skip_first_screenshot=True):
        if currency == 412:
            self.config.CrisisKeySurprise.set(self.keys[412])
        return self.keys[currency]

    def crisis_top(self):
        return self.unlocked

    def crisis_tier_set(self, tier, skip_first_screenshot=True):
        return ROMAN.index(tier) <= self.unlocked

    def crisis_stage_set(self, stage, skip_first_screenshot=True):
        return True

    def crisis_rows(self, tier):
        return self.rows.get(tier, {})

    def crisis_rows_top(self):
        self.tops += 1

    def crisis_surprise_open(self, tier):
        # One that is won is gone (12-29), also one that was won when it was open before
        return {stage: stage.id in self.best for stage in self.rows.get(tier, {})
                if stage.kind == 'surprise' and (stage.id, 1) not in self.runs}

    def combat(self, cost, limit=0, reserve=0, claim=True):
        stage = self.crisis_stage
        won = stage.difficulty < self.lose
        self.combat_result = 'won' if won else 'lost'
        self.combat_defeated = not won
        kind = 412 if stage.kind == 'surprise' else 411
        self.combat_claimed = min(limit or 99, self.keys[kind]) if won else 0
        self.keys[kind] -= self.combat_claimed
        if won and stage in self.rows.get(stage.difficulty, {}):
            self.rows[stage.difficulty][stage] = True
        self.runs.append((stage.id, self.combat_claimed))
        return self.combat_claimed


@pytest.fixture
def day(monkeypatch):
    state = {'day': '2026-12-22'}  # a Tuesday: 6 days left in the week
    monkeypatch.setattr('tasks.crisis.crisis.server_date', lambda: date.fromisoformat(state['day']))
    monkeypatch.setattr(tiers, 'server_day', lambda: state['day'])
    monkeypatch.setattr(type(Config('template', task='Crisis').CrisisRunsToday), 'update', lambda self: None)
    # The stages of 620 are any stages with a walk here, those of 637 the ones whose way is not proven
    monkeypatch.setattr(stage_route, 'UNPROVEN', {637})
    return state


@pytest.fixture
def memory(monkeypatch, tmp_path):
    out = TierMemory(Config('template'), folder=str(tmp_path))
    monkeypatch.setattr('tasks.crisis.crisis.TierMemory', lambda config: out)
    return out


def test_unproven_scenes():
    # 10402 on 12-23: she fell on the way to the third place. 10509, 10609: no fight there yet
    unproven = {stage.id for stage in CrisisStage.all() if stage_route.StageRoute.unproven(stage.dungeon_id)}
    assert unproven == {10101, 10201, 10302, 10402, 10501, 10601, 10304, 10404, 10506, 10606, 10509, 10609}


class TestAuto:
    def test_defaults(self, day):
        main = StubCrisis({})
        assert (main.config.Crisis.Stage, main.config.Crisis.KeyUse) == ('auto', 'auto')

    @pytest.mark.parametrize('date,keys,today,runs', [
        ('2026-12-21', 5, 0, 1),   # Monday, one for each day while they last
        ('2026-12-21', 10, 0, 4),
        ('2026-12-22', 9, 0, 4),
        ('2026-12-22', 3, 0, 1),
        ('2026-12-22', 3, 1, 0),   # the key of today is used
        ('2026-12-27', 6, 0, 6),   # Sunday: the 5 keys of Monday would be lost over 10
        ('2026-12-27', 0, 0, 0),
    ])
    def test_runs(self, day, date, keys, today, runs):
        day['day'] = date
        main = StubCrisis({})
        main.config.CrisisRunsToday.Value = today
        assert main.crisis_runs_auto(keys) == runs

    @pytest.mark.parametrize('stage', ['auto', 'CrisisStage_10403'])
    def test_a_claim_counts_though_the_way_back_fails(self, day, monkeypatch, stage):
        # 12-24: the key was claimed, then the game was stuck. The run after the restart has none to spend
        main = StubCrisis({4: {10403: True}}, keys=9)
        main.config.Crisis.Stage, main.config.Crisis.KeyUse = stage, 'fixed'
        main.config.Crisis.DailyRuns = 1

        def combat(cost, limit=0, reserve=0, claim=True):
            main.combat_claimed = 1
            raise GameStuckError('Wait too long')
        monkeypatch.setattr(main, 'combat', combat)
        with pytest.raises(GameStuckError):
            main.run()
        assert main.config.CrisisRunsToday.Value == 1
        monkeypatch.setattr(main, 'combat', lambda **kwargs: pytest.fail('a second key'))
        main.run()

    def test_first_clears_then_the_rest(self, day):
        main = StubCrisis({6: {10601: False, 10602: False, 10603: True}}, keys=9)
        main.run()
        # 4 runs today: the two stages never cleared, then the others
        assert main.runs == [(10601, 1), (10602, 1), (10601, 2)]
        assert main.config.CrisisRunsToday.Value == 4
        assert main.delays == [{'server_update': True}]

    def test_stages_without_a_walk_first(self, day):
        # The order of the list on 12-23
        main = StubCrisis({5: {10501: False, 10502: False, 10503: False, 10504: False, 10506: False}}, keys=10)
        main.config.Crisis.KeyUse, main.config.Crisis.DailyRuns = 'fixed', 5
        main.run()
        assert [stage for stage, _ in main.runs][:4] == [10503, 10504, 10501, 10502]

    def test_unproven_way(self, day):
        # 10506, 10606, 10404: the way to their second place is over boulders, no fight walked it yet
        main = StubCrisis({6: {10606: False, 10602: False}}, keys=9)
        main.run()
        assert main.runs[0] == (10602, 1)
        assert not [stage for stage, _ in main.runs if stage == 10606]
        # Nothing else on the tier: the one below, not given up as lost
        main = StubCrisis({6: {10606: False}, 5: {10501: True}}, keys=9)
        main.run()
        assert main.runs == [(10501, 4)]
        # Cleared before, it is not farmed either: a stall pays nothing, the tier below does
        main = StubCrisis({6: {10606: True, 10603: True}}, keys=9)
        main.run()
        assert main.runs == [(10603, 4)]
        main = StubCrisis({6: {10606: True}, 5: {10506: True}, 4: {10403: True}}, keys=9)
        main.run()
        assert main.runs == [(10403, 4)]
        main = StubCrisis({6: {10606: True}}, keys=9)
        main.run()
        assert main.runs == [] and main.delays == [{'server_update': True}]

    def test_only_proven_stages_of_the_list(self, day, monkeypatch, memory):
        monkeypatch.setattr(stage_route, 'UNPROVEN', {620, 637})
        rows = {tier: {stage.id: False for stage in CrisisStage.all()
                       if stage.kind == 'regular' and stage.difficulty == tier} for tier in range(1, 7)}
        main = StubCrisis(rows, keys=10)
        main.config.Crisis.KeyUse = 'fixed'
        main.config.Crisis.LowerFirstClears = True
        main.run()
        fought = [CrisisStage.find(f'CrisisStage_{stage}') for stage, _ in main.runs]
        assert fought and not [stage for stage in fought if stage_route.StageRoute.unproven(stage.dungeon_id)]
        left_out = memory.unproven['crisis']['stages']
        assert '外围清扫' in left_out and '别怪我没拦着' in left_out

    def test_unproven_way_by_hand(self, day, monkeypatch):
        # The player's own choice is played, with one line that says so
        monkeypatch.setattr(stage_route, 'UNPROVEN', {620, 637})
        lines = []
        monkeypatch.setattr('tasks.crisis.crisis.logger.warning', lines.append)
        for stage, warned in ((10402, 1), (10403, 0)):
            main = StubCrisis({4: {stage: False}}, keys=9)
            main.config.Crisis.Stage = f'CrisisStage_{stage}'
            main.run()
            assert [ident for ident, _ in main.runs] == [stage]
            assert len([line for line in lines if '实战走通过' in line]) == warned
            lines.clear()

    def test_unproven_way_below(self, day):
        main = StubCrisis({6: {10601: True}, 4: {10404: False}}, keys=9)
        main.config.Crisis.LowerFirstClears = True
        main.run()
        assert main.runs == [(10601, 4)]

    def test_first_clears_below_off(self, day):
        main = StubCrisis({6: {10601: True}, 5: {10501: False}}, keys=9)
        main.run()
        assert main.runs == [(10601, 4)]

    def test_cleared_tier_not_opened_again(self, day, tmp_path, monkeypatch):
        memory = TierMemory(Config('template'), folder=str(tmp_path))
        monkeypatch.setattr('tasks.crisis.crisis.TierMemory', lambda config: memory)
        looked = []

        class Counted(StubCrisis):
            def crisis_rows(self, tier):
                looked.append(tier)
                return super().crisis_rows(tier)

        rows = {6: {10601: True}, 2: {10201: True, 10202: True}, 1: {10101: True}}
        for _ in range(2):
            main = Counted(rows, keys=6)
            main.config.Crisis.LowerFirstClears = True
            main.run()
        # Tier II is cleared as a whole. I shows one of its two stages: looked at again
        assert looked == [6, 5, 4, 3, 2, 1, 6, 5, 4, 3, 1]
        assert not memory.cleared('crisis', 2, 3)

    def test_first_clears_below_before_repeats(self, day):
        main = StubCrisis({6: {10601: True}, 5: {10501: True}, 4: {10401: True, 10402: False},
                           3: {10301: False}}, keys=9)
        main.config.Crisis.LowerFirstClears = True
        main.run()
        assert main.runs == [(10402, 1), (10301, 1), (10601, 2)]

    def test_first_clear_below_lost(self, day):
        # It is left out, the tier above is not given up
        main = StubCrisis({6: {10601: True}, 4: {10402: False}}, keys=6)
        main.config.Crisis.LowerFirstClears = True
        fight = main.combat

        def combat(cost, limit=0, **kwargs):
            main.lose = 4 if main.crisis_stage.id == 10402 else 9
            return fight(cost, limit=limit, **kwargs)

        main.combat = combat
        main.run()
        assert main.runs == [(10402, 0), (10601, 1)]

    def test_a_tier_lower_after_a_loss(self, day):
        main = StubCrisis({6: {10601: False}, 5: {10501: False}, 4: {10401: True}}, keys=8, lose=5)
        main.run()
        assert main.runs == [(10601, 0), (10501, 0), (10401, 3)]

    def test_first_clear_lost_beside_a_won_stage(self, day):
        # The tier is won already: only the new stage is left out
        main = StubCrisis({6: {10601: False, 10602: True}}, keys=6)
        fight = main.combat

        def combat(cost, limit=0, **kwargs):
            main.lose = 6 if main.crisis_stage.id == 10601 else 9
            return fight(cost, limit=limit, **kwargs)

        main.combat = combat
        main.run()
        assert main.runs == [(10601, 0), (10602, 1)]

    def test_locked_tier(self, day):
        main = StubCrisis({6: {10601: False}, 5: {10501: True}}, keys=6, unlocked=5)
        main.run()
        assert main.runs == [(10501, 1)]

    def test_nothing_unlocked_read(self, day):
        main = StubCrisis({6: {10601: False}}, keys=6, unlocked=0)
        main.run()
        assert main.runs == []
        assert main.delays == [{'minute': 60, 'server_update': True}]

    @pytest.mark.parametrize('stage', ['auto', 'CrisisStage_10201'])
    def test_keys_not_read(self, day, stage):
        # Unknown is not 0: the keys of a Sunday would be lost
        main = StubCrisis({6: {10601: True}}, keys=None)
        main.config.Crisis.Stage = stage
        main.run()
        assert main.runs == []
        assert main.delays == [{'minute': 60, 'server_update': True}]

    def test_one_loss_at_a_won_tier(self, day):
        # The tier has a cleared stage: one lost fight does not give it up, two do
        main = StubCrisis({6: {10601: True}, 5: {10501: True}}, keys=6, lose=6)
        main.run()
        assert main.runs == [(10601, 0), (10601, 0), (10501, 1)]

    def test_surprise(self, day):
        main = StubCrisis({6: {20601: False, 10601: True}, 5: {10501: True}}, keys=6, surprise=1)
        main.run()
        # The run of the day first, a surprise fight may be a long one
        assert main.runs == [(10601, 1), (20601, 1)]
        assert main.delays == [{'server_update': True}]
        # Its key is not one of the runs of the day
        assert main.config.CrisisRunsToday.Value == 1

    def test_no_surprise_open(self, day):
        # Its keys are left and one opens while playing: another look today
        main = StubCrisis({6: {10601: True}}, keys=6, surprise=2)
        main.run()
        assert main.runs == [(10601, 1)]
        assert main.delays == [{'minute': 360, 'server_update': True}]

    def test_fixed_runs(self, day):
        main = StubCrisis({6: {10601: True}}, keys=9)
        main.config.Crisis.KeyUse = 'fixed'
        main.config.Crisis.DailyRuns = 2
        main.run()
        assert main.runs == [(10601, 2)]

    def test_chosen_stage(self, day):
        main = StubCrisis({}, keys=9)
        main.config.Crisis.Stage = 'CrisisStage_10201'
        main.run()
        assert main.runs == [(10201, 4)]


class SurpriseCrisis(StubCrisis):
    """The keys and the price are asked for as before a real fight, `price` is what the card of a stage shows"""

    price = 1

    def keys_steady(self, old=None, currency=411):
        return self.keys[currency]

    def crisis_price_right(self):
        return self.price == self.combat_cost

    def combat(self, cost, limit=0, reserve=0, claim=True):
        self.combat_cost, self.combat_limit, self.combat_reserve, self.combat_claim = cost, limit, reserve, claim
        self.combat_done = self.combat_claimed = 0
        if self.crisis_currency == 412 and not self.combat_remaining(self.combat_resource_get()):
            return 0
        return super().combat(cost, limit=limit)


class TestSurpriseFights:
    ROWS = {6: {20601: False, 30601: False, 10601: True}}

    @pytest.mark.parametrize('limit, fought', [(0, []), (1, [20601]), (2, [20601, 30601]),
                                               (3, [20601, 30601])])
    def test_limit_of_the_day(self, day, memory, limit, fought):
        main = SurpriseCrisis(self.ROWS, keys=0, surprise=5)
        main.config.Crisis.SurpriseFights = limit
        main.run()
        assert main.runs == [(ident, 1) for ident in fought]
        # Nothing left to do today: no look every 6 hours for it. Another stage may open while fights are left
        assert main.delays == [{'server_update': True} if limit < 3 else {'minute': 360, 'server_update': True}]

    @pytest.mark.parametrize('best, limit, fought', [
        # 12-29: 拿它们热身 with B, 已确认目标 with S, five keys and two fights
        ((30601,), 5, [20601, 30601]), ((20601,), 5, [30601, 20601]),
        # The one that has stars left, wherever it stands in the list
        ((20601,), 1, [30601]), ((20601, 30601), 1, [20601])])
    def test_stars_first(self, day, memory, best, limit, fought):
        main = SurpriseCrisis(self.ROWS, keys=0, surprise=5)
        main.config.Crisis.SurpriseFights = limit
        main.best = best
        main.run()
        assert main.runs == [(ident, 1) for ident in fought]

    @image('crisis/catalog_surprise.webp')
    def test_page(self, main: Crisis):
        main.crisis_rows_still = True
        assert main.crisis_tier_selected() == 'VI'
        rows = main.crisis_rows_read()
        assert len(rows) == 8 and rows[-1].center[1] > ROWS_END
        assert {stage.id: best for stage, best in main.crisis_surprise_open(6).items()} == {20601: False, 30601: True}
        main.crisis_stage = CrisisStage.find('CrisisStage_20601')
        assert main.crisis_stage_set(main.crisis_stage) and main.combat_won_before
        assert main.ticket_get() == 5
        main.combat_cost = 1
        assert main.crisis_price_right()

    def test_limit_after_a_restart(self, day, memory, monkeypatch, tmp_path):
        main = SurpriseCrisis(self.ROWS, keys=0, surprise=5, lose=6)
        main.config.Crisis.SurpriseFights = 1

        def cut_off(limit):
            raise RuntimeError('the cloud session is gone')

        fight = main._crisis_combat
        main._crisis_combat = lambda limit: (fight(limit), cut_off(limit))
        with pytest.raises(RuntimeError):
            main.run()
        assert main.runs == [(20601, 0)]
        again = TierMemory(Config('template'), folder=str(tmp_path))
        monkeypatch.setattr('tasks.crisis.crisis.TierMemory', lambda config: again)
        main = SurpriseCrisis(self.ROWS, keys=0, surprise=5)
        main.config.Crisis.SurpriseFights = 1
        main.run()
        assert main.runs == []
        # The next day has its own
        day['day'] = '2026-12-23'
        main.run()
        assert main.runs == [(20601, 1)]

    @pytest.mark.parametrize('price', [2, 3, None])
    def test_price_above_the_data(self, day, memory, price):
        # 12-23: a chest that cost 3 was won with 2 keys and left there
        main = SurpriseCrisis(self.ROWS, keys=0, surprise=2)
        main.price = price
        main.run()
        assert main.runs == []
        # Each was searched in the list, the next one is looked for from its start
        assert main.tops == 2
        assert memory.begun('crisis_surprise') == 0

    def test_lost_stage_once_a_visit(self, day, memory):
        main = SurpriseCrisis({6: {20601: False}}, keys=0, surprise=5, lose=6)
        main.config.Crisis.SurpriseFights = 10
        main.run()
        assert main.runs == [(20601, 0)]

    def test_no_keys(self, day, memory):
        main = SurpriseCrisis(self.ROWS, keys=6, surprise=0)
        main.run()
        assert main.runs == [(10601, 1)]
        assert main.delays == [{'server_update': True}]

    @pytest.mark.parametrize('keys', [6, 5])
    def test_neither_counts_against_the_other(self, day, memory, keys):
        # auto: 6 keys on a Tuesday are one run, 5 too as long as nothing was run today
        main = SurpriseCrisis(self.ROWS, keys=keys, surprise=5)
        main.run()
        assert main.runs == [(10601, 1), (20601, 1), (30601, 1)]
        assert main.config.CrisisRunsToday.Value == 1
        assert memory.begun('crisis_surprise') == 2

    def test_tier_of_the_world_level(self, day, memory):
        # A stage two tiers below is not one that is open now, its page is not opened for it
        main = SurpriseCrisis({5: {20501: False}, 4: {20401: False}}, keys=0, surprise=5)
        main.run()
        assert main.runs == [(20501, 1)]

    @pytest.mark.parametrize('keys, price, begun', [(5, 1, 1), (5, 3, 0), (0, 1, 0), (None, 1, 0)])
    def test_counted_as_it_begins(self, day, memory, monkeypatch, tmp_path, keys, price, begun):
        monkeypatch.setattr('tasks.crisis.crisis.KeyRecord', lambda config: KeyRecord(config, folder=str(tmp_path)))
        main = StubCrisis({}, surprise=keys)
        monkeypatch.setattr(main, 'ticket_read', lambda currency, where='catalog': keys if currency == 412 else 9)
        monkeypatch.setattr(main, 'ui_page_appear', lambda page: True)
        monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
        monkeypatch.setattr('tasks.crisis.crisis.STEADY_TIME', 0.2)
        monkeypatch.setattr('tasks.crisis.crisis.Digit.ocr_single_line', lambda self, image: price)
        main.crisis_stage = CrisisStage.find('CrisisStage_20601')
        main._crisis_tiers = memory
        main.combat_cost, main.combat_limit, main.combat_claim = 1, 1, True
        main.combat_reserve = main.combat_done = 0
        main.config.Crisis.SurpriseFights = 1
        assert main.combat_remaining(main.combat_resource_get()) == begun
        assert memory.begun('crisis_surprise') == begun
        # combat() enters it again after a win without its chest: that would be a second one of the day
        assert not main.combat_remaining(main.combat_resource_get())
        assert memory.begun('crisis_surprise') == begun

    def test_open_by_its_card(self, clock, monkeypatch):
        # 12-29: the page opened with the surprise stage selected, and its row was not found
        class CardOcr:
            def __init__(self, area, name=''):
                pass

            def detect_and_ocr(self, image):
                return [BoxedResult((800, 90, 1000, 120), text, 0.9) for text in ('07:37:00', '拿它们热身')]

        monkeypatch.setattr('tasks.crisis.crisis.Ocr', CardOcr)
        main = Crisis(Config('template'), device=StageList(clock))
        main.crisis_rows_wait = lambda: None
        main.crisis_rows_read = lambda: []
        assert {stage.id: best for stage, best in main.crisis_surprise_open(6).items()} == {20601: False}
        # The card of another tier says nothing about this one
        assert main.crisis_surprise_open(5) == {}

    @pytest.mark.parametrize('spent, unpaid', [(1, 0), (0, 2)])
    def test_no_chest(self, day, memory, monkeypatch, spent, unpaid):
        # Straight to MVP: the keys tell that a win was paid
        main = SurpriseCrisis(self.ROWS, keys=0, surprise=3)
        main.config.Crisis.SurpriseFights = 10
        monkeypatch.setattr(main, 'ui_page_appear', lambda page: True)
        fight = main.combat

        def combat(cost, limit=0, **kwargs):
            done = fight(cost, limit=limit)
            main.keys[412] += main.combat_claimed - spent * bool(done)
            main.combat_claimed = 0
            return done
        main.combat = combat
        main.run()
        assert len(main.runs) == 2 and main.keys[412] == 3 - spent * 2
        assert main.combat_claimed == spent
        assert memory.fights['crisis_surprise']['unpaid'] == unpaid
