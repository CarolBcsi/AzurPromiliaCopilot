"""
EventSim: the training sims of an event, 花会缘结之约 (60001) and 刃鸣！狩猎盛典！ (60002), run after run.

    events page, tab of the sim -> its own page (hub) -> a run in progress goes on, or the next direction starts one
    -> the run (tasks/event/sim/run.py) -> 修行任务 -> the next run, until the goal of the settings is reached

What a sim is comes from assets/event/sim/<id>.json, a new one needs its data and the templates of its skin.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.event.sim.asset import SIM_HUB_CHECK, SIM_HUB_RUNNING, SIM_START_CONFIRM
from assets.freebies.asset import EVENT_CHECK
from module.base.button import ClickButton
from tasks.base.page import page_event
from tasks.event.keywords import GameEvent
from tasks.event.page import EVENT_TABS
from tasks.event.sim.run import SimRun

# 确认 of the tab of a sim, it stands a little lower on one of them
SIM_EVENT_GO = ClickButton((960, 614, 1060, 622), name='SIM_EVENT_GO')
# The arrow of 缘起 / 启程 on the page of the event
SIM_HUB_START = {
    60001: ClickButton((936, 464, 960, 488), name='SIM_HUB_START'),
    60002: ClickButton((936, 516, 960, 540), name='SIM_HUB_START'),
}


class EventSim(SimRun):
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
