"""
The pages of a training sim (花会缘结之约, 刃鸣！狩猎盛典！) and what is written on them. The two events have the same
pages in other colours and moved a little, so a page is told by a language-free icon of each event (assets/event/sim)
and the texts are read in boxes that hold both.
"""
import re
from dataclasses import dataclass

from alasio.logger import logger

from assets.combat.finish.asset import DEFEAT_CHECK
from assets.event.sim.asset import (
    SIM_CARD_LEAVE, SIM_CARD_START, SIM_DAY_CHECK, SIM_END_CHECK, SIM_GUILD_CHECK, SIM_HUB_CHECK, SIM_OUTING_CHECK,
    SIM_PANEL_CHECK, SIM_RESULT_CHECK, SIM_RUN_CHECK, SIM_SHOP_LEAVE, SIM_TEAM_CLOSE, SIM_TEXT_BUTTON,
    SIM_TEXT_NEXT, SIM_TRAIN_CHECK, SIM_TRIAL_SKIP, SIM_TRIAL_START, SIM_TRIAL_TEAM)
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.event.sim.data import SimData
from tasks.event.stage import EnlargedOcr

# Run page
OCR_SIM_STAMINA = Ocr((262, 242, 398, 270), name='OCR_SIM_STAMINA')
OCR_SIM_ATTRS = Ocr((36, 408, 420, 438), name='OCR_SIM_ATTRS')
# 下次考核推荐：修行境界1, the end tells the next trial
OCR_SIM_TRIAL_RANK = Ocr((70, 264, 402, 292), name='OCR_SIM_TRIAL_RANK')
# 剩余 3 DAYS, a digit in the hand of the event
OCR_SIM_DAYS = {
    60001: Ocr((948, 34, 986, 92), name='OCR_SIM_DAYS'),
    60002: Ocr((980, 30, 1022, 92), name='OCR_SIM_DAYS'),
}
# 3/3 right of it
OCR_SIM_ACTIONS = Ocr((1040, 56, 1160, 88), name='OCR_SIM_ACTIONS')
OCR_SIM_MONEY = Ocr((590, 24, 758, 56), name='OCR_SIM_MONEY')
# 下次出征后需还款：40000 below it
OCR_SIM_DEBT = Ocr((510, 54, 748, 77), name='OCR_SIM_DEBT')
OCR_SIM_STATUS = Ocr((30, 485, 420, 622), name='OCR_SIM_STATUS')
# The face behind the stamina: green in a good mood, blue in a calm one, else low
SIM_MOOD_AREA = (336, 244, 418, 268)
SIM_TRAIN = ClickButton((1002, 330, 1024, 440), name='SIM_TRAIN')
SIM_REST = ClickButton((1100, 440, 1132, 540), name='SIM_REST')

# Training page: the four trainings, the chosen one stands higher
SIM_TRAIN_X = (433, 571, 708, 845)
SIM_TRAIN_Y = 588
SIM_TRAIN_CHOSEN_Y = 552
# The name of the chosen one has left the row of the others
SIM_TRAIN_NAME_Y = (653, 663)
# LV.1 of the chosen one, which stands higher still when it is sure to fail
SIM_LEVEL_Y = (630, 653)
SIM_LEVEL_LOST_Y = (598, 622)
# The bubbles +25 at the four gauges, in the order of the attributes. One that gains nothing has none
OCR_SIM_GAINS = {
    60001: tuple(Ocr((x - 30, y - 14, x + 30, y + 12), name='OCR_SIM_GAIN')
                 for x, y in ((1040, 287), (1190, 287), (1040, 439), (1190, 439))),
    60002: tuple(Ocr((x - 30, y - 14, x + 30, y + 12), name='OCR_SIM_GAIN')
                 for x, y in ((1069, 252), (1221, 252), (1069, 393), (1221, 393))),
}
# 修行失败率 33%, the number from the middle of the chosen training
SIM_FAIL_AREA = {60001: (8, 500, 80, 520), 60002: (42, 490, 114, 510)}
OCR_SIM_SUPPORTS = Ocr((62, 92, 98, 120), name='OCR_SIM_SUPPORTS')
OCR_SIM_TRAIN_STAMINA = Ocr((815, 58, 910, 86), name='OCR_SIM_TRAIN_STAMINA')

# Outing map
OCR_SIM_POINTS = Ocr((1085, 60, 1260, 90), name='OCR_SIM_POINTS')
OCR_SIM_MAP = tuple(EnlargedOcr(area, name='OCR_SIM_MAP') for area in (
    (120, 250, 420, 670), (400, 250, 760, 706), (740, 250, 1240, 600), (740, 590, 1000, 706)))
# From the label of an event up to its picture
SIM_PIN_UP = 38
# From the days an event stays up to its label
SIM_PIN_DAYS = 17
# Title of an event, - 融冬湖神·一 -
OCR_SIM_TITLE = Ocr((820, 156, 1230, 196), name='OCR_SIM_TITLE')
# The options 1. 2. 3. end the text of an event. Long ones begin higher, then all of the text is read
OCR_SIM_OPTIONS = Ocr((810, 440, 1240, 640), name='OCR_SIM_OPTIONS')
OCR_SIM_TEXT = Ocr((810, 200, 1240, 640), name='OCR_SIM_TEXT')

# 返回 of the result of a trial
SIM_RESULT_BACK = ClickButton((925, 614, 1065, 626), name='SIM_RESULT_BACK')
# 再挑战 of a result that can be fought again, and the star of the last score goal
SIM_RESULT_AGAIN = ClickButton((660, 598, 820, 618), name='SIM_RESULT_AGAIN')
SIM_RESULT_STAR = (846, 260, 869, 283)
# 再挑战 of CHALLENGE FAILED, 试炼开始 below the team of a trial
OCR_SIM_END_SCORE = Ocr((1085, 180, 1200, 208), name='OCR_SIM_END_SCORE')
SIM_END_BACK = ClickButton((1040, 661, 1140, 679), name='SIM_END_BACK')
SIM_FAILED_AGAIN = ClickButton((710, 566, 930, 588), name='SIM_FAILED_AGAIN')
SIM_TRIAL_GO = ClickButton((850, 624, 980, 641), name='SIM_TRIAL_GO')
# A tap that does nothing on any page of a run, it goes on where a tap anywhere does
SIM_TAP = ClickButton((610, 285, 670, 315), name='SIM_TAP')


@dataclass
class SimTraining:
    """One training as its page shows it"""
    index: int
    level: int
    gains: dict
    fail: float
    supports: int


@dataclass
class SimPin:
    """An event on the outing map"""
    x: int
    y: int
    label: str
    days: int
    # Its event once its card was read, and the taps for it
    event: int = None
    tries: int = 0

    @property
    def button(self):
        x, y = self.x, self.y - SIM_PIN_UP
        return ClickButton((x - 12, y - 12, x + 12, y + 12), name='SIM_PIN')

    def same(self, other):
        return abs(self.x - other.x) < 12 and abs(self.y - other.y) < 12


@dataclass
class SimOption:
    """A line of the options of an event"""
    number: int
    text: str
    x: int
    y: int

    @property
    def button(self):
        return ClickButton((self.x - 60, self.y - 6, self.x + 60, self.y + 6), name=f'SIM_OPTION_{self.number}')


def parse_attrs(results, attrs):
    """
    Args:
        results (list): OCR results of the row of values, left to right
        attrs (list[int]):

    Returns:
        dict[int, int] | None: None if not all of them were read
    """
    rows = [(r.center[0], int(m[1])) for r in results if (m := re.search(r'(\d+)', r.ocr_text))]
    if len(rows) != len(attrs):
        return None
    return dict(zip(attrs, [value for _, value in sorted(rows)]))


def parse_gain(text):
    """
    Args:
        text (str): Bubble at a gauge, +25

    Returns:
        int: 0 without a bubble
    """
    m = re.fullmatch(r'\D{0,2}(\d{1,3})\D?', text.replace(' ', ''))
    return int(m[1]) if m else 0


def parse_options(results):
    """
    Args:
        results (list): OCR results of the text of an event

    Returns:
        list[SimOption]: 1. 2. 3., a long one takes two lines
    """
    rows = sorted(((int(r.center[1]), int(r.center[0]), r.ocr_text.strip()) for r in results))
    out = []
    for y, x, text in rows:
        m = re.match(r'([1-9])\s*[.．、,]\s*(.*)', text)
        if m and int(m[1]) == len(out) + 1:
            out.append(SimOption(int(m[1]), '', x, y))
    for index, option in enumerate(out):
        # The number may be read apart from its text, which stands beside it or goes on in the line below
        end = out[index + 1].y - 12 if index + 1 < len(out) else option.y + 40
        parts = sorted((max(y - option.y - 11, 0) // 12, x, text) for y, x, text in rows if option.y - 12 < y < end)
        option.text = re.sub(r'^[1-9]\s*[.．、,]\s*', '', ''.join(text for *_, text in parts))
    return out


class SimPage:
    """
    Mixin of a UI: reads the pages of the sim `self.sim`.
    """
    sim: SimData

    def sim_page(self):
        """
        Returns:
            str: Name of the page of the run on the screenshot, '' if it is none of them
        """
        if self.appear(SIM_PANEL_CHECK):
            if self.appear(SIM_CARD_START) and self.appear(SIM_CARD_LEAVE):
                return 'card'
            if self.appear(SIM_TEXT_BUTTON):
                return 'text_button'
            if self.appear(SIM_TEXT_NEXT):
                return 'text_next'
            return 'text'
        if self.appear(SIM_SHOP_LEAVE):
            return 'shop'
        if self.appear(SIM_END_CHECK):
            return 'end'
        if self.appear(SIM_GUILD_CHECK):
            return 'guild'
        if self.appear(SIM_TEAM_CLOSE):
            return 'team'
        if self.appear(SIM_OUTING_CHECK):
            return 'outing'
        if self.appear(SIM_TRAIN_CHECK):
            return 'train'
        if self.appear(SIM_RUN_CHECK):
            return 'trial' if self.appear(SIM_TRIAL_START) else 'run'
        if self.appear(SIM_DAY_CHECK):
            return 'day'
        if self.appear(SIM_RESULT_CHECK):
            return 'result'
        if self.appear(SIM_TRIAL_TEAM):
            return 'trial_team'
        if self.appear(DEFEAT_CHECK):
            return 'defeat'
        if self.appear(SIM_HUB_CHECK):
            return 'hub'
        return ''

    def sim_layout(self, table):
        """
        Args:
            table (dict): Event id -> what is at another place in each event

        Returns:
            Its entry for this sim. A new event is drawn like the latest one until its own place is known
        """
        return table.get(self.sim.id) or table[max(table)]

    def sim_trial_can_skip(self):
        return self.appear(SIM_TRIAL_SKIP)

    def sim_result_full(self):
        """
        Returns:
            bool: If the trial reached the last of its three score goals
        """
        return self.image_color_count(SIM_RESULT_STAR, color=(255, 220, 60), threshold=190, count=30)

    """
    Run page
    """

    def sim_read_stamina(self, ocr=OCR_SIM_STAMINA):
        m = re.search(r'(\d{1,3})\s*/\s*1\d\d', ocr.ocr_single_line(self.device.image))
        return int(m[1]) if m else None

    def sim_read_attrs(self):
        return parse_attrs(OCR_SIM_ATTRS.detect_and_ocr(self.device.image), self.sim.attrs)

    def sim_read_trial_rank(self):
        """
        Returns:
            int | None: 境界 the next trial recommends
        """
        m = re.search(r'(\d)\D?$', OCR_SIM_TRIAL_RANK.ocr_single_line(self.device.image))
        return int(m[1]) if m else None

    def sim_read_days(self):
        """
        Returns:
            int | None: Days to the next trial, today included
        """
        m = re.search(r'\d', self.sim_layout(OCR_SIM_DAYS).ocr_single_line(self.device.image))
        return int(m[0]) if m and int(m[0]) <= max(self.sim.days) else None

    def sim_read_actions(self):
        m = re.search(r'(\d)\s*/\s*\d', OCR_SIM_ACTIONS.ocr_single_line(self.device.image))
        return int(m[1]) if m else None

    def sim_read_points(self):
        """
        Returns:
            int | None: Outing points left today
        """
        m = re.search(r'(\d)\s*/\s*\d', OCR_SIM_POINTS.ocr_single_line(self.device.image))
        return int(m[1]) if m else None

    def sim_read_money(self):
        text = re.sub(r'\D', '', OCR_SIM_MONEY.ocr_single_line(self.device.image))
        return int(text) if text else None

    def sim_read_debt(self):
        """
        Returns:
            int: To pay after the next trial, with the instalments of what was bought
        """
        m = re.search(r'(\d{4,6})\D*$', OCR_SIM_DEBT.ocr_single_line(self.device.image).replace(',', ''))
        return int(m[1]) if m else 0

    def sim_read_mood(self):
        """
        Returns:
            int: 1 low, 2 calm, 3 good
        """
        if self.image_color_count(SIM_MOOD_AREA, color=(81, 190, 81), threshold=200, count=60):
            return 3
        if self.image_color_count(SIM_MOOD_AREA, color=(62, 150, 222), threshold=200, count=60):
            return 2
        return 1

    def sim_read_status(self):
        """
        Returns:
            list[int]: The 缘 / 机缘 the run has
        """
        out = []
        for r in OCR_SIM_STATUS.detect_and_ocr(self.device.image):
            ident = self.sim.match(r.ocr_text, self.sim.status, threshold=0.75)
            if ident is not None and ident not in out:
                out.append(ident)
        return out

    """
    Training page
    """

    def sim_training_chosen(self):
        """
        Returns:
            int | None: Index of the training that stands higher, None while they move
        """
        up, low = SIM_TRAIN_NAME_Y
        counts = [int((self.device.image[up:low, x - 40:x + 40].min(axis=2) > 215).sum()) for x in SIM_TRAIN_X]
        chosen = [i for i, count in enumerate(counts) if count <= 12]
        if len(chosen) != 1 or sorted(counts)[1] < 80:
            return None
        return chosen[0]

    def sim_read_level(self, x, rows):
        ocr = Ocr((x - 35, rows[0], x + 35, rows[1]), name='OCR_SIM_LEVEL')
        m = re.search(r'V\D{0,2}(\d)', ocr.ocr_single_line(self.device.image), re.IGNORECASE)
        return int(m[1]) if m else None

    def sim_read_training(self):
        """
        Returns:
            SimTraining | None: The chosen training, None while the page moves
        """
        index = self.sim_training_chosen()
        if index is None:
            return None
        x, fail = SIM_TRAIN_X[index], 0.0
        level = self.sim_read_level(x, SIM_LEVEL_Y)
        if level is None:
            level, fail = self.sim_read_level(x, SIM_LEVEL_LOST_Y), 1.0
            if level is None:
                return None
        gains = {attr: parse_gain(ocr.ocr_single_line(self.device.image))
                 for attr, ocr in zip(self.sim.attrs, self.sim_layout(OCR_SIM_GAINS))}
        if not any(gains.values()):
            return None
        if not fail:
            left, up, right, low = self.sim_layout(SIM_FAIL_AREA)
            ocr = Ocr((x + left, up, x + right, low), name='OCR_SIM_FAIL')
            if m := re.search(r'(\d{1,3})\s*%', ocr.ocr_single_line(self.device.image)):
                fail = min(int(m[1]) / 100, 1.0)
        m = re.search(r'(\d)$', OCR_SIM_SUPPORTS.ocr_single_line(self.device.image))
        return SimTraining(index=index, level=level, gains=gains, fail=fail, supports=int(m[1]) if m else 0)

    def sim_training_button(self, index, chosen=False):
        x, y = SIM_TRAIN_X[index], SIM_TRAIN_CHOSEN_Y if chosen else SIM_TRAIN_Y
        return ClickButton((x - 18, y - 12, x + 18, y + 12), name=f'SIM_TRAINING_{index + 1}')

    """
    Outing
    """

    def sim_read_pins(self):
        """
        Returns:
            list[SimPin]: Events on the map by their labels, or by the days below a label that was not read
        """
        labels = {normalize(name) for name in self.sim.labels}
        pins, digits = [], []
        for ocr in OCR_SIM_MAP:
            for r in ocr.detect_and_ocr(self.device.image):
                x, y = (int(v) for v in r.center)
                text = normalize(r.ocr_text)
                if m := re.fullmatch(r'\D{0,2}(\d)', text):
                    digits.append((x, y, int(m[1])))
                elif self.sim.match_label(text, labels):
                    pin = SimPin(x, y, text, 0)
                    if not any(pin.same(p) for p in pins):
                        pins.append(pin)
        for x, y, days in digits:
            near = [p for p in pins if abs(p.x - x) < 24 and 8 < y - p.y < 26]
            if near:
                near[0].days = days
            else:
                pin = SimPin(x, y - SIM_PIN_DAYS, '', days)
                if not any(pin.same(p) for p in pins):
                    pins.append(pin)
        logger.attr('SimPins', [(p.x, p.y, p.label, p.days) for p in pins])
        return pins

    def sim_read_event(self):
        """
        Returns:
            int | None: The event whose card or text is open
        """
        text = re.sub(r'^\W+|\W+$', '', OCR_SIM_TITLE.ocr_single_line(self.device.image))
        return self.sim.match(text, self.sim.events)

    def sim_read_options(self):
        """
        Returns:
            list[SimOption]:
        """
        return parse_options(OCR_SIM_OPTIONS.detect_and_ocr(self.device.image)) \
            or parse_options(OCR_SIM_TEXT.detect_and_ocr(self.device.image))
