"""
What stands before a run of a training sim: which endings were reached (追忆), the direction of the next run and the
supporters it starts with.
"""
import re
from dataclasses import dataclass

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.event.sim.asset import SIM_START_CONFIRM, SIM_TEAM_CLOSE
from module.base.button import ClickButton, get_button
from module.ocr.ocr import Ocr, area_offset
from module.ui.draggable_list import DragList
from tasks.event.sim.reward import SimReward

# The arrow of 缘起 / 启程 on the page of the event
SIM_HUB_START = {
    60001: ClickButton((936, 464, 960, 488), name='SIM_HUB_START'),
    60002: ClickButton((936, 516, 960, 540), name='SIM_HUB_START'),
}
SIM_HUB_MEMORY = ClickButton((1200, 640, 1236, 664), name='SIM_HUB_MEMORY')
# 追忆 shows the name of an ending below its picture once it was reached, two rows of them
OCR_SIM_MEMORY = (Ocr((180, 335, 1110, 375), name='OCR_SIM_MEMORY'), Ocr((330, 612, 950, 660), name='OCR_SIM_MEMORY'))
# The directions are five strips. The one that was tapped opens to the right, those before it move to the left
SIM_DIRECTION_X = (532, 690, 848, 1005, 1165)
SIM_DIRECTION_STEP = 157
SIM_DIRECTION_LEFT = 116
# 确定 of the first direction, those of the others follow in the same steps
SIM_CONFIRM_X = 525
SIM_CONFIRM_AREA = (190, 545, 1200, 650)
# 初始助阵伙伴(2/5) and 队伍编成 of the first direction
OCR_SIM_TEAM_COUNT = (300, 166, 462, 192)
SIM_TEAM_OPEN = (506, 172, 550, 184)
# The supporters to choose from, each with its effect and a button below
OCR_SIM_TEAM = Ocr((835, 128, 1218, 622), name='OCR_SIM_TEAM')
SIM_TEAM_LIST = DragList('SIM_TEAM_LIST', area=(850, 140, 1215, 615), drag_vector=(0.45, 0.55),
                         drag_area=(960, 200, 1010, 590), direction='down')


@dataclass
class SimHelper:
    """A row of the list of supporters"""
    text: str
    chosen: bool
    y: int

    @property
    def button(self):
        return ClickButton((1100, self.y - 6, 1170, self.y + 6), name='SIM_HELPER')

    def worth(self, attr):
        """
        Args:
            attr (dict | None): Names of the attribute the run needs

        Returns:
            float: 修行效果提升5% counts by its percent. 1 point more at each training is worth about 3 % of it when it is
                the attribute of the ending, less when it is another
        """
        m = re.search(r'(\d)\s*[%％]', self.text)
        out = int(m[1]) if m else 0
        if attr and any(attr[lang] in self.text for lang in ('cn', 'jp')):
            return out + 3
        return out + ('额外' in self.text or '追加' in self.text)


def parse_helpers(results):
    """
    Args:
        results (list): OCR results of the list of supporters

    Returns:
        list[SimHelper]: Those that can be chosen, the fixed ones have no button
    """
    rows = sorted(results, key=lambda r: r.center[1])
    out, text = [], []
    for row in rows:
        word = re.sub(r'\W', '', row.ocr_text)
        if row.center[0] > 1070 and len(word) <= 4 and any(w in word for w in ('选择', '選択')):
            if text:
                out.append(SimHelper(''.join(text), word not in ('选择', '選択'), int(row.center[1])))
            text = []
        elif re.search(r'\d\s*[%％]', word + row.ocr_text):
            text = [row.ocr_text]
        elif text:
            text.append(row.ocr_text)
    return out


class SimStart(SimReward):
    def sim_read_memories(self, count):
        """
        Args:
            count (int): Endings reached, as the page of the sim says

        Returns:
            set[int]: Their ids

        Pages:
            in: page of the sim
            out: page of the sim
        """
        if not count:
            return set()
        if count >= len(self.sim.ends):
            return set(self.sim.ends)
        self.sim_hub_open(SIM_HUB_MEMORY)
        names = [(ident, end) for ident, end in self.sim.ends.items()]
        found = set()
        # The pictures come in after the page
        for _ in self.loop(timeout=10):
            found = set()
            for ocr in OCR_SIM_MEMORY:
                for row in ocr.detect_and_ocr(self.device.image):
                    ident = self.sim.match(row.ocr_text, dict(names))
                    if ident is not None:
                        found.add(ident)
            if len(found) >= count:
                break
        else:
            logger.warning(f'Read {len(found)} of {count} endings')
        logger.attr('SimEndings', sorted(found))
        self.sim_hub_back()
        return found

    def sim_direction_open(self):
        """
        Returns:
            tuple[int, ClickButton] | None: The direction that is open and its 确定, None if none is
        """
        found = get_button(SIM_START_CONFIRM).match_multi(self.device.image, search=SIM_CONFIRM_AREA)
        if not found:
            return None
        x1, y1, x2, y2 = found[0].area
        index = round(((x1 + x2) / 2 - SIM_CONFIRM_X) / SIM_DIRECTION_STEP)
        # The ornament is at the right end of the button
        return index, ClickButton((x1 - 140, y1 + 4, x1 - 20, y2 - 4), name='SIM_START_CONFIRM')

    def sim_start(self, end):
        """
        Args:
            end (int): Ending to play for

        Returns:
            bool: If a run began

        Pages:
            in: page of the sim without a run in progress
            out: any page of the run, or page of the sim
        """
        logger.hr(f'Sim start {self.sim.ends[end]["name"]["cn"]}', level=2)
        ends = sorted(self.sim.ends)
        wanted = ends.index(end)
        filled = started = False
        settled = Timer(1.5, count=3).start()
        for _ in self.loop(timeout=150):
            page = self.sim_page()
            if page not in ('', 'hub', 'team'):
                return True
            if self.handle_sim_guide():
                settled.reset()
                continue
            if self.appear(POPUP_CONFIRM):
                # Nothing of a start asks a question as far as is known
                logger.warning('The start of a run asks something, leave it')
                self.handle_popup_cancel()
                started = False
                continue
            if page == 'hub':
                settled.reset()
                if not started:
                    self.click_interval(self.sim_layout(SIM_HUB_START), interval=5)
                continue
            if page == 'team':
                self.sim_pick_team(self.sim.goal(end))
                filled = True
                settled.reset()
                continue
            opened = self.sim_direction_open()
            if opened is None:
                if not started and settled.reached():
                    self.click_interval(self.sim_direction_button(wanted), interval=4)
                continue
            index, confirm = opened
            if index != wanted:
                self.click_interval(self.sim_direction_button(wanted, index), interval=4)
                continue
            if not filled and not self.sim_team_full(index):
                x = index * SIM_DIRECTION_STEP
                self.click_interval(ClickButton(area_offset(SIM_TEAM_OPEN, (x, 0)), name='SIM_TEAM_OPEN'), interval=4)
                continue
            if self.click_interval(confirm, interval=8):
                started = True
        logger.warning('The run did not start')
        return False

    @staticmethod
    def sim_direction_button(index, opened=None):
        """
        Args:
            index (int): Direction to tap
            opened (int | None): The one that is open
        """
        x = SIM_DIRECTION_X[index]
        if opened is not None and index < opened:
            x = SIM_DIRECTION_LEFT + index * SIM_DIRECTION_STEP
        return ClickButton((x - 20, 320, x + 20, 350), name=f'SIM_DIRECTION_{index + 1}')

    def sim_team_full(self, index):
        """
        Returns:
            bool: If the first team has no place left, 初始助阵伙伴(5/5)
        """
        area = area_offset(OCR_SIM_TEAM_COUNT, (index * SIM_DIRECTION_STEP, 0))
        m = re.search(r'(\d)\s*/\s*(\d)', Ocr(area, name='OCR_SIM_TEAM_COUNT').ocr_single_line(self.device.image))
        return m is not None and m[1] == m[2]

    def sim_pick_team(self, goal):
        """
        Fills the first team with the supporters that help the ending most.

        Args:
            goal (tuple[int, int] | None): Attribute of the ending

        Pages:
            in: list of supporters
            out: page of the directions
        """
        attr = self.sim.attr_names[goal[0]] if goal else None
        seen = {}

        def look():
            for row in parse_helpers(OCR_SIM_TEAM.detect_and_ocr(self.device.image)):
                seen.setdefault(row.text, row)

        SIM_TEAM_LIST.insight(self, find=look)
        best = sorted(seen.values(), key=lambda row: -row.worth(attr))
        logger.attr('SimHelpers', [(row.worth(attr), row.text) for row in best])
        places = max(self.sim.starts[str(end)]['extra'] for end in self.sim.ends)
        wanted = {row.text for row in best[:places]}

        def pick():
            for row in parse_helpers(OCR_SIM_TEAM.detect_and_ocr(self.device.image)):
                if row.text in wanted and not row.chosen:
                    return row
            return None

        # From the end of the list back to its start. The game takes no more than there are places
        for _ in range(places + 1):
            row = SIM_TEAM_LIST.insight(self, find=pick, forward=False)
            if row is None:
                break
            self.device.click(row.button)
            wanted.discard(row.text)
            self.wait_until_stable(SIM_TEAM_LIST.button, timeout=Timer(1.5, count=3))
        for _ in self.loop(timeout=10):
            if not self.appear(SIM_TEAM_CLOSE):
                break
            self.appear_then_click(SIM_TEAM_CLOSE, interval=2)
