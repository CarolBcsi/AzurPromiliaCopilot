import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import GET_SHOWCASE, SURVEY_CHECK
from module.base.button import ClickButton
from module.ocr.ocr import DigitCounter
from tasks.base.ui import UI
from tasks.freebies.notice import red_dots

# 奇波侦查队, an event of the events page (game_events 7001, game_events_kibo_survey): for 7 days a list of 5 kibo
# opens each day, each listed kibo caught gives 2-4 points, kibo caught before the day opens count too.
# The rewards of a day wait on its progress bar, one tap takes every reward reached; there is no 领取 text,
# so the 领取 sweep of the events does not see them.

# Points of the selected day and the points of its last reward, "10 侦查进度 /10"
OCR_SURVEY_POINTS = DigitCounter((684, 596, 752, 632), name='OCR_SURVEY_POINTS')
# Rewards of the progress bar: x of the icon and the points it needs (game_events_reward, para 6 and 10).
# A claimed reward turns into a green check.
SURVEY_SLOTS = ((955, 6), (1178, 10))
SURVEY_SLOT_Y = 606
# Day tabs DAY1..DAY7, a tab with a reward waiting has a red dot at its upper right, 37 px right of its centre
SURVEY_DAY_X = (606, 693, 783, 871, 960, 1048, 1135)
SURVEY_DAY_Y = 335
SURVEY_DAY_DOTS = (560, 310, 1215, 337)
SURVEY_DAY_DOT_OFFSET = 37
# The 5 kibo cards of the selected day
SURVEY_CARDS = ClickButton((562, 375, 1205, 552), name='SURVEY_CARDS')


def green_check(image, x, y=SURVEY_SLOT_Y):
    """
    Returns:
        bool: If the reward icon at x is a green check, the look of a claimed reward
    """
    pixels = image[y - 14:y + 14, x - 16:x + 16].astype(np.int16)
    r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    return int(((g > 150) & (g - r > 40) & (g - b > 20)).sum()) >= 30


class SurveyReward(UI):
    def survey_claimable_slot(self):
        """
        Returns:
            ClickButton | None: The first reward of the selected day reached and not claimed

        Pages:
            in: the tab 奇波侦查队 of page_event
        """
        points, _, total = OCR_SURVEY_POINTS.ocr_single_line(self.device.image)
        if not total:
            return None
        for x, need in SURVEY_SLOTS:
            if points >= need and not green_check(self.device.image, x):
                area = (x - 18, SURVEY_SLOT_Y - 16, x + 18, SURVEY_SLOT_Y + 16)
                return ClickButton(area, name=f'SURVEY_REWARD_{need}')
        return None

    def handle_get_showcase(self, interval=2):
        """
        获得！ with a single item shown alone, e.g. an egg, closed by a tap anywhere

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(GET_SHOWCASE, interval=interval):
            return True
        return False

    def survey_claim_day(self):
        """
        Take the rewards of the selected day.

        Returns:
            int: Rewards claimed

        Pages:
            in: the tab 奇波侦查队 of page_event
            out: the tab 奇波侦查队 of page_event
        """
        claimed = 0
        settle = Timer(1.5, count=3)
        for _ in self.loop(timeout=30):
            if self.handle_get_showcase():
                settle.clear()
                continue
            if self.handle_reward():
                settle.clear()
                continue
            if not self.appear(SURVEY_CHECK):
                settle.clear()
                continue
            slot = self.survey_claimable_slot()
            if slot is not None:
                settle.clear()
                if self.get_interval_timer(slot, interval=3).reached():
                    logger.info(f'Kibo survey claim {slot}')
                    self.device.click(slot)
                    self.interval_reset(slot, interval=3)
                    claimed += 1
                continue
            if not settle.started():
                settle.start()
            if settle.reached():
                break
        return claimed

    def survey_days_waiting(self):
        """
        Returns:
            list[ClickButton]: Day tabs with a reward waiting, from DAY1 to DAY7
        """
        days = []
        for x, _ in red_dots(self.device.image, SURVEY_DAY_DOTS):
            centre = min(SURVEY_DAY_X, key=lambda day: abs(x - SURVEY_DAY_DOT_OFFSET - day))
            day = SURVEY_DAY_X.index(centre) + 1
            days.append(ClickButton((centre - 35, SURVEY_DAY_Y - 13, centre + 35, SURVEY_DAY_Y + 13),
                                    name=f'SURVEY_DAY{day}'))
        days.sort(key=lambda button: button.area[0])
        return days

    def survey_claim(self):
        """
        Take the rewards of every day of 奇波侦查队 that has some waiting.

        Returns:
            int: Rewards claimed

        Pages:
            in: the tab 奇波侦查队 of page_event
            out: the tab 奇波侦查队 of page_event
        """
        logger.hr('Kibo survey', level=3)
        if not self.appear(SURVEY_CHECK):
            logger.warning('Not on the tab 奇波侦查队')
            return 0
        claimed = self.survey_claim_day()
        visited = set()
        for _ in range(len(SURVEY_DAY_X)):
            self.device.screenshot()
            days = [day for day in self.survey_days_waiting() if day.name not in visited]
            if not days:
                break
            day = days[0]
            visited.add(day.name)
            logger.info(f'Kibo survey {day} has a reward waiting')
            self.device.click(day)
            # The cards of the day slide in
            self.wait_until_stable(SURVEY_CARDS, timeout=Timer(3, count=6))
            claimed += self.survey_claim_day()
        logger.attr('SurveyClaimed', claimed)
        return claimed
