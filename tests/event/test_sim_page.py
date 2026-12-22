"""
The pages of the training sims, JP frames of 2026-12-22. Every page is told by an icon that both clients share.
"""
import pytest
from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CONFIRM
from assets.event.sim.asset import SIM_ENDLESS_RESULT, SIM_HUB_RUNNING, SIM_SOUL_SKIP
from tasks.base.page import page_event_sim
from tasks.event.sim.page import OCR_SIM_END_SCORE
from tasks.event.sim.reward import (
    OCR_SIM_QUEST, OCR_SIM_QUEST_STATE, OCR_SIM_REWARD_STATE, SIM_QUEST_TABS, parse_quests)
from tasks.event.sim.sim import OCR_SIM_LEAVE, EventSim
from tasks.event.sim.start import OCR_SIM_TEAM, parse_helpers
from tests.jp_util import jp

pytestmark = pytest.mark.usefixtures(jp.__name__)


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

    @frame('train_60002')
    def test_train_60002(self, main: EventSim):
        main.sim_load(60002)
        assert main.sim_page() == 'train'
        training = main.sim_read_training()
        assert training.index == 0
        assert training.gains == {201: 45, 202: 5, 203: 5, 204: 5} and training.fail == 0.24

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


    def test_odd_values(self):
        main = object.__new__(EventSim)
        main.sim_load(60002)
        main.state.attrs = {201: 223, 202: 182, 203: 115, 204: 152}
        # 241 and 121 while they count up, JP 2026-12-23
        odd = {201: 1, 202: 231, 203: 212121, 204: 154}
        assert main.sim_attrs_odd(odd) and main.sim_attrs_odd(odd)
        assert not main.sim_attrs_odd({201: 241, 202: 231, 203: 121, 204: 154})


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
