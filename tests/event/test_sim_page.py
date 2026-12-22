"""
The pages of the training sims, JP frames of 2026-12-22. Every page is told by an icon that both clients share.
"""
import os

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CONFIRM
from assets.event.sim.asset import (
    SIM_ENDLESS_APPLY, SIM_ENDLESS_GO, SIM_ENDLESS_RESULT, SIM_HUB_RUNNING, SIM_SOUL_SKIP)
from tasks.base.page import page_event_sim
from tasks.event.sim.digits import SIM_DIGITS
from tasks.event.sim.endless import OCR_SIM_ENDLESS_CARD, OCR_SIM_ENDLESS_USED
from tasks.event.sim.page import OCR_SIM_ATTRS, OCR_SIM_END_SCORE, OCR_SIM_GAINS, SIM_TRAIN_MOOD_AREA
from tasks.event.sim.reward import (
    OCR_SIM_QUEST, OCR_SIM_QUEST_STATE, OCR_SIM_REWARD_STATE, SIM_QUEST_TABS, parse_quests)
from tasks.event.sim.sim import OCR_SIM_LEAVE, EventSim
from tasks.event.sim.start import OCR_SIM_TEAM, parse_helpers
from tests.jp_util import jp

pytestmark = pytest.mark.usefixtures(jp.__name__)


def load_image(name):
    return image_load(os.path.join(os.path.dirname(__file__), f'../../collection/event/sim/jp_sim_{name}.webp'))


def frame(name):
    return image(f'event/sim/jp_sim_{name}.webp')


class TestHub:
    @frame('hub_60001')
    def test_60001(self, main: EventSim):
        main.sim_load(60001)
        assert main.sim_page() == 'hub' and main.appear(SIM_HUB_RUNNING)
        assert main.ui_get_current_page() == page_event_sim
        assert main.sim_read_endings() == 2

    @frame('hub_60002')
    def test_60002(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'hub' and main.appear(SIM_HUB_RUNNING)
        assert main.ui_get_current_page() == page_event_sim
        assert main.sim_read_endings() == 1


class TestRun:
    @frame('run_60001')
    def test_run_60001(self, main: EventSim):
        main.sim_load(60001)
        assert main.sim_page() == 'run'
        # Values nobody has seen before are read twice
        assert not main.sim_update_state() and main.sim_update_state()
        state = main.state
        assert (state.day, state.actions, state.stamina, state.mood) == (0, 3, 100, 2)
        assert state.attrs == {101: 60, 102: 60, 103: 80, 104: 60}
        # The attribute with the points of the start is what the run is for
        assert state.end == 103

    @frame('run_60002')
    def test_run_60002(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'run'
        # Values nobody has seen before are read twice
        assert not main.sim_update_state() and main.sim_update_state()
        state = main.state
        assert (state.day, state.actions, state.stamina, state.mood) == (0, 3, 130, 2)
        assert state.attrs == {201: 80, 202: 100, 203: 80, 204: 80}
        assert (state.money, state.debt, state.end) == (10000, 20000, 202)

    @frame('train_60001')
    def test_train_60001(self, main: EventSim):
        main.sim_load(60001)
        assert main.sim_page() == 'train'
        training = main.sim_read_training()
        assert training.index == 2
        assert training.gains == {101: 3, 102: 0, 103: 15, 104: 3} and training.fail == 0
        assert main.sim_read_gauges() == {101: 60, 102: 60, 103: 80, 104: 60}
        assert main.sim_read_mood(SIM_TRAIN_MOOD_AREA) == 2

    @frame('train_60002')
    def test_train_60002(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'train'
        training = main.sim_read_training()
        assert training.index == 0
        assert training.gains == {201: 45, 202: 5, 203: 5, 204: 5} and training.fail == 0.24
        assert main.sim_read_gauges() == {201: 787, 202: 475, 203: 440, 204: 572}
        assert main.sim_read_mood(SIM_TRAIN_MOOD_AREA) == 3 and main.sim_read_money() == 17247

    @frame('outing_60002')
    def test_outing(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'outing'
        assert len(main.sim_read_pins()) == 5

    @frame('trial_team_60002')
    def test_trial_team(self, main: EventSim):
        assert main.sim_page() == 'trial_team'

    @frame('result_60002')
    def test_result(self, main: EventSim):
        assert main.sim_page() == 'result' and main.sim_result_full()

    @frame('end_60002')
    def test_end(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'end'
        assert OCR_SIM_END_SCORE.ocr_single_line(main.device.image).strip() == '9818'

    @frame('leave')
    def test_leave(self, main: EventSim):
        assert main.appear(POPUP_CONFIRM)
        assert '保存' in OCR_SIM_LEAVE.ocr_single_line(main.device.image)

    @frame('giveup')
    def test_give_up(self, main: EventSim):
        # Throws the run away, never confirmed
        assert main.appear(POPUP_CONFIRM)
        assert '保存' not in OCR_SIM_LEAVE.ocr_single_line(main.device.image)

    @pytest.mark.parametrize('ident, gains', [
        (60001, ['+3', '', '+15', '+3']),
        (60002, ['+45', '+5', '+5', '+5']),
    ])
    def test_digits(self, ident, gains):
        main = object.__new__(EventSim)
        main.sim_load(ident)
        frame = load_image(f'train_{ident}')
        assert [SIM_DIGITS.read(frame, ocr.area, light=False, height=(10, 18)).strip('| ')
                for ocr in main.sim_layout(OCR_SIM_GAINS)] == gains
        frame = load_image(f'run_{ident}')
        row = '60 60 80 60' if ident == 60001 else '80 100 80 80'
        assert SIM_DIGITS.read(frame, OCR_SIM_ATTRS.area).strip('| ') == row

    @frame('options_60001')
    def test_options_60001(self, main: EventSim):
        main.sim_load(60001)
        assert main.sim_page() == 'text' and main.sim_options_ready()
        assert [o.number for o in main.sim_read_options()] == [1, 2, 3]

    @frame('options_60002')
    def test_options_60002(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_options_ready()
        assert [o.number for o in main.sim_read_options()] == [1, 2, 3]

    @frame('outing_60002')
    def test_no_options(self, main: EventSim):
        main.sim_load(60002)
        assert not main.sim_options_ready()

    @frame('guild_done_60002')
    def test_hunts_done(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'guild'
        assert main.sim_hunts_over() == {3, 4, 5}

    def test_odd_values(self):
        main = object.__new__(EventSim)
        main.sim_load(60002)
        # 241 and 121 while they count up, JP 2026-12-23
        odd = {201: 1, 202: 231, 203: 212121, 204: 154}
        assert main.sim_attrs_odd(odd) and main.sim_attrs_odd(odd)
        attrs = {201: 241, 202: 231, 203: 121, 204: 154}
        assert main.sim_attrs_odd({**attrs, 201: 235}) and main.sim_attrs_odd(attrs)
        assert not main.sim_attrs_odd(attrs)


class TestStart:
    @frame('memory_60002')
    def test_memories(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_memories_shown() == {201}

    @frame('direction_60001')
    def test_direction_60001(self, main: EventSim):
        assert main.sim_direction_open()[0] == 2
        assert not main.sim_team_full(2)

    @frame('direction_60002')
    def test_direction_60002(self, main: EventSim):
        assert main.sim_direction_open()[0] == 1
        assert not main.sim_team_full(1)

    @frame('team_60001')
    def test_team(self, main: EventSim):
        main.sim_load(60001)
        assert main.sim_page() == 'team'
        rows = parse_helpers(OCR_SIM_TEAM.detect_and_ocr(main.device.image))
        assert [row.chosen for row in rows][-1] is False and sum(row.chosen for row in rows) >= 2
        # The last one raises 洞察 at each training
        attrs = main.sim.attr_names
        assert rows[-1].worth(attrs[104]) > rows[-1].worth(attrs[103]) > rows[1].worth(attrs[103])


class TestReward:
    @frame('rewards_60002')
    def test_rewards(self, main: EventSim):
        texts = [r.ocr_text for r in OCR_SIM_REWARD_STATE.detect_and_ocr(main.device.image)]
        assert texts.count('受け取る') == 1 and texts.count('進行中') == 3

    @frame('soul')
    def test_soul(self, main: EventSim):
        assert main.appear(SIM_SOUL_SKIP)

    @frame('quests1_60002')
    def test_first_tab(self, main: EventSim):
        rows = parse_quests(OCR_SIM_QUEST.detect_and_ocr(main.device.image),
                            OCR_SIM_QUEST_STATE.detect_and_ocr(main.device.image))
        assert [(row.have, row.need, row.is_endless) for row in rows] == [
            (25, 100, False), (11, 20, False), (30, 120, False)]
        assert main.sim_tab_selected(SIM_QUEST_TABS[0]) and not main.sim_tab_selected(SIM_QUEST_TABS[1])

    @frame('quests_60002')
    def test_second_tab(self, main: EventSim):
        rows = parse_quests(OCR_SIM_QUEST.detect_and_ocr(main.device.image),
                            OCR_SIM_QUEST_STATE.detect_and_ocr(main.device.image))
        assert [(row.have, row.need, row.is_endless) for row in rows] == [
            (0, 20000, True), (9818, 10000, False), (9818, 12000, False), (9818, 15000, False)]
        assert main.sim_tab_selected(SIM_QUEST_TABS[1]) and not main.sim_tab_selected(SIM_QUEST_TABS[0])

    @frame('endless_60002')
    def test_endless(self, main: EventSim):
        main.sim_load(60002)
        assert main.appear(SIM_ENDLESS_RESULT) and main.sim_page() == ''

    @frame('endless_main_60002')
    def test_endless_main(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == '' and main.appear(SIM_ENDLESS_GO) and not main.appear(SIM_ENDLESS_APPLY)
        assert main.sim_endless_number(OCR_SIM_ENDLESS_USED) == 9818

    @frame('endless_cards_60001')
    def test_endless_cards(self, main: EventSim):
        main.sim_load(60001)
        assert main.sim_page() == '' and main.appear(SIM_ENDLESS_APPLY) and not main.appear(SIM_ENDLESS_GO)
        assert main.sim_endless_number(OCR_SIM_ENDLESS_CARD) == 8756
