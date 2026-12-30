"""
What the endings and missions of a training sim pay: 灵子奖励 with a reward for one, two, three and all endings,
修行任务 with its two tabs. Both open from the page of the sim. The third icon there, the event shop, is not touched.
"""
import re
from dataclasses import dataclass

import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.event.sim.asset import SIM_BACK, SIM_HUB_CHECK, SIM_SOUL_SKIP
from module.base.button import ClickButton
from module.base.frames import save_frame
from module.base.words import has_any_word, variants
from module.exception import GameStuckError
from module.ocr.ocr import Ocr
from tasks.event.sim.page import SimPage

SIM_HUB_REWARD = ClickButton((52, 654, 72, 674), name='SIM_HUB_REWARD')
SIM_HUB_QUEST = ClickButton((142, 654, 162, 674), name='SIM_HUB_QUEST')
# The endings reached, 2/5 below 追忆
OCR_SIM_ENDINGS = Ocr((1186, 652, 1250, 680), name='OCR_SIM_ENDINGS')
SIM_QUEST_TABS = (ClickButton((500, 42, 540, 60), name='SIM_QUEST_TAB_1'),
                  ClickButton((880, 42, 920, 60), name='SIM_QUEST_TAB_2'))
# The state of the missions at their right end. What can be claimed is at the top, what was claimed at the bottom
OCR_SIM_QUEST_STATE = Ocr((1130, 110, 1240, 660), name='OCR_SIM_QUEST_STATE')
OCR_SIM_QUEST = Ocr((516, 110, 930, 660), name='OCR_SIM_QUEST')
SIM_QUESTS = ClickButton((500, 110, 1240, 660), name='SIM_QUESTS')
OCR_SIM_REWARD_STATE = Ocr((520, 490, 1012, 556), name='OCR_SIM_REWARD_STATE')
SIM_REWARDS = ClickButton((520, 380, 1030, 556), name='SIM_REWARDS')
SIM_REWARD_CLOSE = ClickButton((1084, 237, 1100, 253), name='SIM_REWARD_CLOSE')
# The button of the reward for the first ending, the states of those for two, three and all of them
SIM_REWARD_FIRST = ClickButton((596, 532, 624, 546), name='SIM_REWARD_FIRST')
SIM_REWARD_PLACES = tuple(ClickButton((x - 14, 500, x + 14, 514), name='SIM_REWARD_PLACE') for x in (766, 872, 978))


@dataclass
class SimQuest:
    """A mission that is not done yet"""
    text: str
    have: int
    need: int

    @property
    def is_endless(self):
        """「试炼」模式中, 最高分数超过 10,000: from the endless trial, not from a run"""
        return has_any_word(self.text, '试炼') or '試練' in self.text


def parse_quests(texts, states):
    """
    Args:
        texts (list): OCR results of what the missions ask for
        states (list): OCR results of their state

    Returns:
        list[SimQuest]: Those in progress
    """
    out = []
    for state in states:
        if not has_any_word(state.ocr_text, '进行中'):
            continue
        y = state.center[1]
        text = ''.join(r.ocr_text for r in sorted(texts, key=lambda r: r.center[1]) if -50 < r.center[1] - y < 40)
        count = re.search(r'(\d+)/(\d+)$', text)
        if not count:
            continue
        have, need = int(count[1]), int(count[2])
        if need == 1:
            # The endless trial only says 0/1
            numbers = [int(v.replace(',', '')) for v in re.findall(r'\d[\d,]*', text[:count.start()])]
            need = max(numbers, default=1)
        out.append(SimQuest(text, have, need))
    return out


class SimReward(SimPage):
    # If the last sim_claim() is sure that nothing is left to claim
    sim_claimed = False

    def sim_read_endings(self):
        """
        Returns:
            int | None: Endings reached so far
        """
        m = re.search(r'(\d)\s*/\s*\d', OCR_SIM_ENDINGS.ocr_single_line(self.device.image))
        return int(m[1]) if m else None

    def sim_count_endings(self):
        """
        A number read while the page comes in can be another one, and an ending would be played twice.

        Returns:
            int: Endings reached so far, the same on two screenshots in a row

        Raises:
            GameStuckError: If it is not readable, no run is chosen without it

        Pages:
            in: page of the sim
        """
        last = None
        for _ in self.loop(timeout=5):
            count = self.sim_read_endings()
            if count is not None and count == last and count <= len(self.sim.ends):
                return count
            last = count
        raise GameStuckError('The number of endings is not readable')

    def handle_sim_reward(self):
        """
        A 灵子 comes with a page of its own before the list of what was got

        Returns:
            bool: If clicked
        """
        return self.handle_reward() or self.appear_then_click(SIM_SOUL_SKIP, interval=2)

    def sim_hub_open(self, button):
        """
        Pages:
            in: page of the sim
            out: what the button opens
        """
        for _ in self.loop(timeout=20):
            if self.appear(SIM_HUB_CHECK):
                self.click_interval(button, interval=4)
                continue
            return
        logger.warning(f'{button} did not open')

    def sim_marked(self, button):
        """
        Args:
            button (ClickButton): SIM_HUB_REWARD or SIM_HUB_QUEST

        Returns:
            bool: If it has the red mark, so there is something to claim behind it
        """
        left, up, right, _ = button.area
        mark = self.device.image[up - 20:up, right - 2:right + 20].astype(np.int16)
        return bool((mark[..., 0] - mark[..., 1:].max(axis=2) > 90).mean() > 0.08)

    def sim_mark_stays(self, button):
        """
        Returns:
            bool: If the red mark is still there a moment after the page of the sim is back
        """
        gone = Timer(0.5, count=2)
        for _ in self.loop(timeout=2):
            if not self.appear(SIM_HUB_CHECK) or self.sim_marked(button):
                gone.clear()
            elif gone.start().reached():
                return False
        return True

    def sim_hub_back(self, close=None):
        """
        Args:
            close (ClickButton): Of a page without the usual one

        Pages:
            in: a page opened from the page of the sim
            out: page of the sim
        """
        for _ in self.loop(timeout=30):
            if self.appear(SIM_HUB_CHECK):
                return
            if self.handle_sim_reward():
                continue
            if close is None:
                # The X of the page of the sim is paler and leaves the event, see sim_hub_guides()
                if self.match_template(MENU_CLOSE, interval=3):
                    self.device.click(MENU_CLOSE)
                else:
                    self.appear_then_click(SIM_BACK, interval=3)
            else:
                self.click_interval(close, interval=3)

    def sim_tab_selected(self, tab):
        return self.image_color_count(tab, color=(235, 233, 233), threshold=225, count=200)

    def sim_claim_rows(self, ocr):
        """
        Claim whatever a page has ready.

        Args:
            ocr (Ocr): Where its buttons are

        Returns:
            list: OCR results of the states that are left
        """
        confirm = Timer(1.5, count=2)
        rows = []
        for _ in self.loop(timeout=60):
            if self.handle_sim_reward():
                confirm.clear()
                continue
            rows = ocr.detect_and_ocr(self.device.image)
            ready = [r for r in rows if r.ocr_text in variants('领取') or r.ocr_text.endswith('取る')]
            if ready:
                confirm.clear()
                x, y = ready[0].center
                button = ClickButton((x - 25, y - 8, x + 25, y + 8), name='SIM_CLAIM')
                self.claims_forget(button)
                if self.click_interval(button, interval=3):
                    logger.info('Claim a reward of the training sim')
                continue
            if rows and confirm.start().reached():
                break
        return rows

    def sim_claim_places(self):
        """
        One tap where the reward of an ending is, if its state is none that is known. CN 花会 2026-12-24: the one for
        all endings read 出, never 领取, and its 灵子 stayed.

        Pages:
            in: rewards of the endings
            out: the same
        """
        rows = OCR_SIM_REWARD_STATE.detect_and_ocr(self.device.image)
        save_frame(self.device.image, 'event', 'sim_reward')
        # At these places the page of the sim has the way to a run
        if self.appear(SIM_HUB_CHECK) or not any(
                has_any_word(r.ocr_text, '进行中', '已完成', '已领取', '领取') for r in rows):
            logger.warning(f'Not the page of the rewards: {[r.ocr_text for r in rows]}')
            return
        for place in (*SIM_REWARD_PLACES, SIM_REWARD_FIRST):
            x, y = (place.area[0] + place.area[2]) // 2, (place.area[1] + place.area[3]) // 2
            text = ''.join(r.ocr_text for r in rows if abs(r.center[0] - x) < 45 and abs(r.center[1] - y) < 16)
            # The place of the first one is empty once it is claimed
            if has_any_word(text, '进行中', '已完成', '已领取') or not text and place is SIM_REWARD_FIRST:
                continue
            logger.info(f'The state of a reward reads {text!r}, claim it by its place')
            self.device.click(place)
            quiet = Timer(2.5, count=4).start()
            for _ in self.loop(timeout=20):
                if self.handle_sim_reward():
                    quiet.reset()
                elif quiet.reached():
                    break

    def sim_claim(self):
        """
        Claims everything. sim_claimed tells afterwards if it is sure that nothing is left to claim now or later: no red
        mark, and every mission was read as claimed. For another goal than the rewards those in progress may stay.

        Returns:
            list[SimQuest]: Missions that are left

        Pages:
            in: page of the sim
            out: page of the sim
        """
        logger.hr('Sim claim', level=2)
        self.sim_hub_open(SIM_HUB_REWARD)
        self.sim_claim_rows(OCR_SIM_REWARD_STATE)
        self.sim_hub_back(SIM_REWARD_CLOSE)
        if self.sim_mark_stays(SIM_HUB_REWARD):
            self.sim_hub_open(SIM_HUB_REWARD)
            self.wait_until_stable(SIM_REWARDS, timeout=Timer(3, count=5))
            self.sim_claim_places()
            self.sim_hub_back(SIM_REWARD_CLOSE)
        self.sim_hub_open(SIM_HUB_QUEST)
        known = ['已领取'] if self.config.EventSim.Goal == 'rewards' else ['已领取', '进行中']
        left, sure = [], True
        for tab in SIM_QUEST_TABS:
            selected = False
            for _ in self.loop(timeout=10):
                selected = self.sim_tab_selected(tab)
                if selected:
                    break
                self.click_interval(tab, interval=2)
            self.wait_until_stable(SIM_QUESTS, timeout=Timer(3, count=5))
            self.sim_claim_rows(OCR_SIM_QUEST_STATE)
            # The rows move up when one is claimed
            self.wait_until_stable(SIM_QUESTS, timeout=Timer(3, count=5))
            states = OCR_SIM_QUEST_STATE.detect_and_ocr(self.device.image)
            sure = sure and selected and bool(states) and all(has_any_word(r.ocr_text, *known) for r in states)
            left += parse_quests(OCR_SIM_QUEST.detect_and_ocr(self.device.image), states)
        self.sim_hub_back()
        marks = [button.name for button in (SIM_HUB_REWARD, SIM_HUB_QUEST) if self.sim_mark_stays(button)]
        if marks:
            file = save_frame(self.device.image, 'event', 'sim_mark')
            logger.warning(f'Something is still to be claimed: {marks}, {file}')
        self.sim_claimed = sure and not marks
        logger.attr('SimQuests', [f'{q.have}/{q.need} {q.text}' for q in left])
        return left
