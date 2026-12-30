import cv2
import numpy as np
from alasio.base.image.imfile import crop
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import EVENT_CHECK, EVENT_TAB_DOT
from module.base.button import ClickButton
from module.base.words import has_word, variants
from module.ocr.ocr import Ocr, area_offset
from module.ui.draggable_list import DragList
from tasks.base.page import page_event
from tasks.base.popup import CLAIMS_MAX
from tasks.event.keywords import GameEvent
from tasks.event.page import countdown_left, event_end
from tasks.event.waiting import event_tabs_seen
from tasks.freebies.notice import red_dots
from tasks.freebies.survey import SurveyReward

# Left tab list of the events page. Unselected tabs have their red dot at x 217-231,
# the label centre is 9 px below the dot. The selected tab is a large banner, its dot sits at x ~290 (EVENT_TAB_DOT):
# the banner may be red itself, so not by its colour (栗栗花的大计划, live 12-26).
EVENT_TAB_DOTS = (205, 90, 245, 640)
# A red banner gives a blob as small as a dot now and then (JP live 12-30: リリカの大作戦 was opened twice). Told
# apart by the red over the green of the row left of it: the paper of the other tabs 0, the banner 48 or more
EVENT_BANNER_RED = 25
# The tab list, dragged on the column of the labels by ~300 px
EVENT_TAB_LIST = DragList('EVENT_TAB_LIST', area=(20, 100, 300, 600), drag_vector=(0.55, 0.65),
                          drag_area=(140, 200, 160, 540))
# Everything right of the tab list. Events differ in layout, but a free reward is always the text 领取
# (已领取 / 已完成 / 进行中 / 前往 are other states and never match), 受け取る on JP.
OCR_EVENT_CLAIM = Ocr((320, 130, 1260, 700), name='OCR_EVENT_CLAIM')
EVENT_CLAIM_TEXTS = variants('领取')
# Width of a line that may be 领取 (34 px, 受け取る 70) or a countdown (09日15時間 110, with 残り： before it 160). The
# lines of the story of an event are longer, to read them takes most of the time
EVENT_SHORT = 170
# A task list of a tab, its rows may be below the fold. Dragged by ~260 px on a line clear of the buttons
EVENT_CONTENT = DragList('EVENT_CONTENT', area=(330, 200, 1250, 640), drag_vector=(0.55, 0.65),
                         drag_area=(790, 280, 810, 580))


def same_picture(image, before, pixels=100):
    """
    Returns:
        bool: If fewer than `pixels` are another colour, a button has more
    """
    return image.shape == before.shape and (cv2.absdiff(image, before).max(axis=2) > 30).sum() < pixels


class EventReward(SurveyReward):
    # When the event of the opened tab ends, None if the tab shows no countdown
    event_tab_end = None
    # The content of the tab when it had no 领取
    event_nothing = None
    # Events of the data whose tab had a red dot in the last sweep
    event_dotted = frozenset()

    def event_claim_buttons(self):
        """
        Reads the countdown of the event as well, event_tab_end

        Returns:
            list[ClickButton]: The 领取 buttons on screen, from top to bottom
        """
        content = self.image_crop(OCR_EVENT_CLAIM.area)
        before = self.event_nothing
        # To read the page takes 1 to 2 s: once while it stays the same
        if before is not None and same_picture(content, before):
            return []

        def keep(line):
            if line.box[2] - line.box[0] > EVENT_SHORT:
                return False
            if before is None:
                return True
            # A shine runs over the button 确认 all the time: what stands there as before is not read again
            box = area_offset(line.box, (-OCR_EVENT_CLAIM.area[0], -OCR_EVENT_CLAIM.area[1]))
            return not same_picture(crop(content, box), crop(before, box), pixels=20)

        buttons = []
        for result in OCR_EVENT_CLAIM.text_lines(self.device.image).read(keep):
            left = countdown_left(result.ocr_text)
            if left is not None:
                self.event_tab_end = event_end(left)
            if result.ocr_text in EVENT_CLAIM_TEXTS:
                x, y = result.center
                buttons.append(ClickButton((x - 30, y - 15, x + 30, y + 15), name=f'EVENT_CLAIM_{x}_{y}'))
        self.event_nothing = None if buttons else content
        return buttons

    def event_tabs(self):
        """
        Returns:
            list[tuple[str, ClickButton]]: Title and button of the tabs with a red dot, from top to bottom.
                The selected tab is not included.
        """
        tabs = []
        for _, y in red_dots(self.device.image, EVENT_TAB_DOTS):
            row = crop(self.device.image, (100, y - 12, 205, y + 3)).astype(np.int16)
            if np.median(row[..., 0] - row[..., 1]) > EVENT_BANNER_RED:
                continue
            title = Ocr((75, y - 5, 215, y + 23), name='OCR_EVENT_TAB').ocr_single_line(self.device.image)
            tabs.append((title, ClickButton((60, y - 5, 215, y + 23), name='EVENT_TAB')))
        return tabs

    def event_claim_visible(self):
        """
        Click 领取 until none is left on screen.

        Returns:
            int: Rewards claimed

        Pages:
            in: page_event
            out: page_event
        """
        claimed = 0
        confirm = Timer(1.5, count=2)
        for _ in self.loop():
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.appear(EVENT_CHECK):
                confirm.clear()
                continue
            buttons = self.event_claim_buttons()
            if buttons:
                if claimed >= CLAIMS_MAX:
                    logger.warning(f'{buttons[0]} still there after {claimed} claims, leave it')
                    break
                confirm.clear()
                self.claims_forget(buttons[0])
                if self.click_interval(buttons[0], interval=3):
                    claimed += 1
                continue
            confirm.start()
            if confirm.reached():
                break
        return claimed

    def event_claim_tab(self):
        """
        Claim the opened tab, the rows of a task list may be below the fold.

        Returns:
            int: Rewards claimed

        Pages:
            in: page_event
            out: page_event
        """
        self.event_tab_end = self.event_nothing = None
        claimed = self.event_claim_visible()
        for _ in range(2):
            if not EVENT_CONTENT.drag(self):
                # Not a list, or at its end
                break
            claimed += self.event_claim_visible()
        return claimed

    def event_tab_open(self, title, button):
        """
        Click a tab until it is selected: the selected tab is a banner and its dot leaves the dot column.
        A click right after a claim or a scroll is ignored while the page animates.

        Pages:
            in: page_event
            out: page_event, the tab opened
        """
        self.interval_clear(button)
        for _ in self.loop(timeout=15):
            if self.handle_reward():
                continue
            if not self.appear(EVENT_CHECK):
                continue
            if title not in [t for t, _ in self.event_tabs()]:
                break
            self.click_interval(button, interval=2)
        else:
            logger.warning(f'Event tab {title} not opened')
        # The content of the tab slides in
        self.wait_until_stable(EVENT_CONTENT.button, timeout=Timer(3, count=6))

    def event_tab_waits(self):
        """
        Returns:
            bool: If the opened tab still has its red dot, in two pictures in a row: there is more than what was claimed

        Pages:
            in: page_event, a tab opened
        """
        before = False
        for _ in self.loop(timeout=1.5):
            dot = self.appear(EVENT_TAB_DOT)
            if dot and before:
                return True
            before = dot
        return False

    def event_tab_unvisited(self, visited):
        """
        Args:
            visited (set[str]): Titles of the tabs opened in this run

        Returns:
            tuple[str, ClickButton] | None: The first tab on screen with a red dot that was not opened yet
        """
        for tab in self.event_tabs():
            if tab[0] not in visited:
                return tab
        return None

    def event_claim_all(self):
        """
        Open every event tab with a red dot and claim every 领取 in it.
        Tabs come and go with game versions, they are found by their dot, not by name.
        前往 / 前往查看 lead into the gameplay and are never clicked here, the deliveries of an event are for
        tasks/event/delivery.py. A tab that keeps its dot has something to be done: tasks/event/waiting.py keeps it, and
        the player is told before the event ends.

        Returns:
            int: Rewards claimed

        Pages:
            in: Any
            out: page_event
        """
        logger.hr('Event rewards', level=2)
        self.ui_ensure(page_event)
        # The tabs slide in after the page opens
        self.wait_until_stable(EVENT_TAB_LIST.button, timeout=Timer(3, count=6))

        claimed = 0
        visited = set()
        dotted = set()
        seen = []
        for _ in range(30):
            # Down the tab list to the next tab with a red dot, None at its end
            tab = EVENT_TAB_LIST.insight(self, find=lambda: self.event_tab_unvisited(visited))
            if tab is None and claimed:
                # An event that is done goes to the end of the list and the view with it, past the tabs between
                # (原初の星灯り, JP live 12-26: two red dots were not seen)
                tab = EVENT_TAB_LIST.insight(self, find=lambda: self.event_tab_unvisited(visited), forward=False)
            if tab is None:
                break
            title, button = tab
            logger.info(f'Event tab with a red dot: {title}')
            visited.add(title)
            event = GameEvent.find_ocr(title)
            if event is not None:
                dotted.add(event.id)
            self.event_tab_open(title, button)
            claimed += self.event_claim_tab()
            # Events whose rewards are not 领取 buttons
            if has_word(title, '侦查'):
                claimed += self.survey_claim()
            if self.event_tab_waits():
                logger.info(f'Event tab {title} keeps its red dot')
                seen.append((title, self.event_tab_end))
            # Each distinct event tab opens with EVENT_TAB and drags EVENT_CONTENT_DRAG;
            # 6+ active tabs would otherwise trip the 2-button alternating click guard.
            if hasattr(self.device, 'click_record_remove'):
                self.device.click_record_remove('EVENT_TAB')
                self.device.click_record_remove(f'{EVENT_CONTENT.name}_DRAG')
        self.event_dotted = frozenset(dotted)
        event_tabs_seen(self.config, seen)
        logger.attr('EventClaimed', claimed)
        return claimed
