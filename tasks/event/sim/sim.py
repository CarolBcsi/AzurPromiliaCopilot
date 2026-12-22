"""
EventSim: the training sims of an event, 花会缘结之约 (60001) and 刃鸣！狩猎盛典！ (60002), run after run.

    events page, tab of the sim -> its own page -> a run in progress goes on, or the next direction starts one
    -> the run (tasks/event/sim/run.py) -> 灵子奖励, 修行任务 (reward.py), 试炼 (endless.py) and
    邂逅 (growth.py) -> the next run, until the goal of the settings is reached

What a sim is comes from assets/event/sim/<id>.json, a new one needs its data and the templates of its skin.
Config record of an event (tasks/event/record.py), field `sim`: {"end": 202, "best": 9818, "tried": 9818, "more": 0}:
the ending the run in progress is for, the best final score seen, the one the endless trial was last fought with, and
runs played after the last ending.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer, getnow
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import POPUP_CONFIRM
from assets.event.sim.asset import SIM_EARLY_CHECK, SIM_HUB_CHECK, SIM_HUB_RUNNING
from assets.freebies.asset import EVENT_CHECK
from module.base.button import ClickButton
from module.base.words import has_any_word
from module.ocr.ocr import Ocr
from module.turns import TurnLimit, turn_delay
from tasks.base.page import page_event
from tasks.event.keywords import GameEvent
from tasks.event.page import EVENT_TABS
from tasks.event.record import event_record_set, event_records, event_window
from tasks.event.sim.data import SimData
from tasks.event.sim.endless import SimEndless
from tasks.event.sim.growth import SimGrowth
from tasks.event.sim.run import SimRun
from tasks.event.sim.start import SIM_HUB_START, SimStart
from tasks.explore.region_plan import ExplorePanelStore

# 确认 of the tab of a sim, it stands a little lower on one of them
SIM_EVENT_GO = ClickButton((960, 614, 1060, 622), name='SIM_EVENT_GO')
# 是否退出？当前进度将自动保存
OCR_SIM_LEAVE = Ocr((370, 325, 910, 382), name='OCR_SIM_LEAVE')
# 提前体验: what it says on the left, 取消 and 确认
OCR_SIM_EARLY = Ocr((90, 185, 712, 610), name='OCR_SIM_EARLY')
# The two pictures of a line with a quest, each read as one character
SIM_EARLY_ICONS = (97, 684)
SIM_EARLY_CANCEL = ClickButton((800, 630, 860, 652), name='SIM_EARLY_CANCEL')
SIM_EARLY_CONFIRM = ClickButton((1050, 630, 1110, 652), name='SIM_EARLY_CONFIRM')
# Every line of it on 12-23. It asks for nothing, a line that is none of these may
SIM_EARLY_LINES = ('前置任务未完成', '推荐完成前置任务', '完成任务', '完成主线')
# Runs for the missions that ask for a number of trainings or a score, after all endings were reached. Five runs are
# enough for the numbers, a score that these do not reach is out of reach
SIM_MORE_RUNS = 3


class EventSim(SimStart, SimEndless, SimGrowth, SimRun):
    def sim_enter(self):
        """
        Returns:
            bool: False if the events page has no tab of this sim, or it did not open

        Pages:
            in: Any
            out: page of the sim
        """
        event = GameEvent.find(self.sim.id)
        logger.hr(f'Sim enter {event.cn}', level=2)
        self.ui_ensure(page_event)
        # The tabs slide in after the page opens
        self.wait_until_stable(EVENT_TABS.button, timeout=Timer(3, count=6))
        if EVENT_TABS.insight(self, find=lambda: self.event_tab_find(event)) is None \
                and EVENT_TABS.insight(self, find=lambda: self.event_tab_find(event), forward=False) is None:
            logger.info(f'The events page has no {event.cn}')
            return False
        settled = Timer(1.5, count=3).start()
        shown = Timer(1.5, count=3).start()
        for _ in self.loop(timeout=50):
            if self.appear(SIM_EARLY_CHECK):
                if not self.sim_early_wanted():
                    self.click_interval(SIM_EARLY_CANCEL, interval=3)
                    return False
                self.click_interval(SIM_EARLY_CONFIRM, interval=5)
                continue
            if self.appear(SIM_HUB_CHECK):
                if self.handle_sim_guide():
                    settled.reset()
                    continue
                if settled.reached():
                    return True
                continue
            settled.reset()
            if self.handle_reward():
                continue
            if self.appear(EVENT_CHECK):
                tab = self.event_tab_find(event)
                if tab is None:
                    continue
                button, selected = tab
                if not selected:
                    self.click_interval(button, interval=2)
                    shown.reset()
                elif shown.reached():
                    self.click_interval(SIM_EVENT_GO, interval=5)
                continue
            shown.reset()
        logger.warning(f'The page of {event.cn} did not open')
        return False

    def sim_map_open(self):
        """
        Returns:
            bool: If the account explored the map of the event, by the panel the exploration tasks keep
        """
        store = ExplorePanelStore.for_config(self.config)
        regions = store.planes.get(str(self.sim.map * 1000), {}).get('regions', {}) if store and self.sim.map else {}
        return any(region.get('percent') for region in regions.values())

    def sim_early_wanted(self):
        """
        提前体验 takes the quest of the event before the story got there. It costs nothing but the order of the story. A
        map the story did not open yet would be open for the event only, and other tasks would take it for open.

        Returns:
            bool: If the player allows it and the dialog says what is known of it
        """
        if not self.config.EventSim.EarlyUnlock:
            logger.info('The quests before this event are not done, and the settings do not open it early')
            return False
        if not self.sim_map_open():
            logger.warning(f'No 探索度 was read of map {self.sim.map} yet, where the event takes place: do not open it '
                           f'early. It opens with the story, or once an exploration task looked at that map')
            return False
        rows = [row.ocr_text for row in OCR_SIM_EARLY.detect_and_ocr(self.device.image)
                if len(row.ocr_text) > 1 or not any(abs(row.center[0] - x) < 20 for x in SIM_EARLY_ICONS)]
        if rows and all(has_any_word(row, *SIM_EARLY_LINES) for row in rows) and not any(map(str.isdigit, ''.join(rows))):
            return True
        logger.warning(f'提前体验 says something new, leave it: {rows}')
        return False

    def sim_resume(self):
        """
        Pages:
            in: page of the sim with a run in progress
            out: any page of the run
        """
        logger.info('A run is in progress, go on with it')
        for _ in self.loop(timeout=50):
            if self.sim_page() not in ('', 'hub'):
                return
            if self.appear(SIM_HUB_RUNNING):
                self.click_interval(self.sim_layout(SIM_HUB_START), interval=5)

    def sim_leave(self):
        """
        Leaves the run, which the game keeps.

        Pages:
            in: run page
            out: page of the sim
        """
        logger.info('Leave the run, it goes on in the next turn')
        # The way back loads the world, up to a minute on a slow device
        for _ in self.loop(timeout=150):
            if self.appear(POPUP_CONFIRM):
                if '保存' in OCR_SIM_LEAVE.ocr_single_line(self.device.image):
                    self.appear_then_click(POPUP_CONFIRM, interval=2)
                else:
                    self.handle_popup_cancel()
                self.device.stuck_record_clear()
                continue
            page = self.sim_page()
            if page == 'hub':
                return
            if page == 'run':
                self.appear_then_click(MENU_CLOSE, interval=5)

    """
    What to play
    """

    def sim_record(self):
        return event_records(self.config).get(str(self.sim.id), {}).get('sim', {})

    def sim_record_set(self, **values):
        event_record_set(self.config, self.sim.id, sim={**self.sim_record(), **values})

    def sim_next_end(self, done, missions, runs, extra=True):
        """
        Args:
            done (set[int]): Endings reached
            missions (list[SimQuest]): Missions a run can still do something for
            runs (int): Runs already played after the last ending
            extra (bool): If runs after the last ending are wanted

        Returns:
            int | None: Ending of the next run, None if the goal is reached or nothing of it is open yet
        """
        goal = self.config.EventSim.Goal
        ends = sorted(self.sim.ends)

        def is_open(end):
            return len(done) >= self.sim.ends[end]['needs'].get('endings', 0)

        missing = [end for end in ends if end not in done and is_open(end)]
        if goal.startswith('ending_'):
            wanted = ends[int(goal[-1]) - 1]
            if wanted in done:
                return None
            return wanted if is_open(wanted) else next(iter(missing), None)
        if missing:
            return missing[0]
        if extra and goal == 'rewards' and len(done) == len(ends) and missions and runs < SIM_MORE_RUNS:
            # Any ending does, those with an attribute to go for score the most
            return ends[1]
        return None

    def sim_play(self, limit, extra=True):
        """
        Plays the sim that is loaded until its goal is reached.

        Args:
            limit (TurnLimit):
            extra (bool): If runs after the last ending are wanted

        Returns:
            bool: False if the time was up

        Pages:
            in: page of the sim
            out: page of the sim
        """
        while True:
            record = self.sim_record()
            if self.appear(SIM_HUB_RUNNING):
                self.state.end = record.get('end', 0)
                self.sim_resume()
            else:
                if limit.reached():
                    return False
                count = self.sim_read_endings()
                missions = self.sim_claim() if self.config.EventSim.Goal == 'rewards' else []
                if self.sim_endless(missions):
                    missions = self.sim_claim()
                done = self.sim_read_memories(count)
                end = self.sim_next_end(done, missions, record.get('more', 0), extra)
                if end is None:
                    return True
                if count:
                    self.sim_grow(end)
                self.sim_record_set(end=end, more=record.get('more', 0) + (end in done))
                if not self.sim_start(end):
                    logger.warning('This direction is not open yet, look again tomorrow')
                    return True
                self.sim_load(self.sim.id)
                self.state.end = end
            if self.sim_run(until=limit) == 'time':
                self.sim_leave()
                return False
            self.sim_record_set(end=0, best=max(self.sim_score, record.get('best', 0)))

    def sim_events(self):
        """
        Returns:
            list[int]: Event ids of the sims to play now
        """
        chosen = self.config.EventSim.Event
        out = []
        for ident in SimData.all_ids():
            if chosen != 'all' and chosen != str(ident):
                continue
            start, end = event_window(self.config, ident)
            now = getnow()
            if end is not None and now > end or start is not None and now < start:
                logger.info(f'{GameEvent.find(ident).cn} is not running')
                continue
            out.append(ident)
        return out

    @alasio_task('EventSim')
    def run(self):
        limit = TurnLimit(self.config, self.config.EventSim.TimeLimit * 60).start()
        more = False
        events = self.sim_events()
        # An ending pays more than a run after the last one, so the endings of all events come first
        turns = [(ident, False) for ident in events] if len(events) > 1 else []
        turns += [(ident, True) for ident in events]
        for ident, extra in turns:
            self.sim_load(ident)
            if not self.sim_enter():
                continue
            if not self.sim_play(limit, extra=extra):
                more = True
                break
        self.ui_goto_main()
        if not more:
            logger.info('Nothing left to play in the training sims for today')
        turn_delay(self.config, more=more)
