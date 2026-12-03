from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import EVENT_CHECK
from module.base.base import match_image
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.page import page_event
from tasks.freebies.notice import red_dots
from tasks.freebies.survey import SurveyReward

# Left tab list of the events page. Unselected tabs have their red dot at x 217-231,
# the label centre is 9 px below the dot. The selected tab is a large banner, its dot sits at x ~290.
EVENT_TAB_DOTS = (205, 90, 245, 640)
EVENT_TAB_LIST = ClickButton((20, 100, 300, 600), name='EVENT_TAB_LIST')
# Everything right of the tab list. Events differ in layout, but a free reward is always the text 领取
# (已领取 / 已完成 / 进行中 / 前往 are other states and never match).
OCR_EVENT_CLAIM = Ocr((320, 130, 1260, 700), name='OCR_EVENT_CLAIM')
EVENT_CONTENT = ClickButton((330, 200, 1250, 640), name='EVENT_CONTENT')


class EventReward(SurveyReward):
    def event_claim_buttons(self):
        """
        Returns:
            list[ClickButton]: The 领取 buttons on screen, from top to bottom
        """
        results = OCR_EVENT_CLAIM.detect_and_ocr(self.device.image)
        buttons = []
        for result in results:
            if result.ocr_text == '领取':
                x, y = result.center
                buttons.append(ClickButton((x - 30, y - 15, x + 30, y + 15), name=f'EVENT_CLAIM_{x}_{y}'))
        return buttons

    def event_tabs(self):
        """
        Returns:
            list[tuple[str, ClickButton]]: Title and button of the tabs with a red dot, from top to bottom.
                The selected tab is not included.
        """
        tabs = []
        for _, y in red_dots(self.device.image, EVENT_TAB_DOTS):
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
                confirm.clear()
                button = buttons[0]
                if self.get_interval_timer(button, interval=3).reached():
                    logger.info(f'Event claim {button}')
                    self.device.click(button)
                    self.interval_reset(button, interval=3)
                    claimed += 1
                continue
            if not confirm.started():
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
        claimed = self.event_claim_visible()
        for _ in range(2):
            before = self.image_crop(EVENT_CONTENT)
            self.device.drag((800, 560), (800, 300), name='EVENT_CONTENT_DOWN')
            self.wait_until_stable(EVENT_CONTENT, timeout=Timer(2, count=4))
            if match_image(self.image_crop(EVENT_CONTENT), before, similarity=0.95):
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
            if self.get_interval_timer(button, interval=2).reached():
                self.device.click(button)
                self.interval_reset(button, interval=2)
        else:
            logger.warning(f'Event tab {title} not opened')
        # The content of the tab slides in
        settle = Timer(2, count=4).start()
        for _ in self.loop():
            if self.handle_reward():
                settle.reset()
                continue
            if settle.reached():
                break

    def event_tab_list_scroll(self):
        """
        Returns:
            bool: If the list moved, False at its end
        """
        before = self.image_crop(EVENT_TAB_LIST)
        self.device.drag((150, 520), (150, 220), name='EVENT_TAB_LIST_DOWN')
        self.wait_until_stable(EVENT_TAB_LIST, timeout=Timer(2, count=4))
        return not match_image(self.image_crop(EVENT_TAB_LIST), before, similarity=0.95)

    def event_claim_all(self):
        """
        Open every event tab with a red dot and claim every 领取 in it.
        Tabs come and go with game versions, they are found by their dot, not by name.
        前往 / 前往查看 lead into the gameplay and are never clicked.

        Returns:
            int: Rewards claimed

        Pages:
            in: Any
            out: page_event
        """
        logger.hr('Event rewards', level=2)
        self.ui_ensure(page_event)
        # The tabs slide in after the page opens
        settle = Timer(1.5, count=3).start()
        for _ in self.loop():
            if settle.reached():
                break

        claimed = 0
        visited = set()
        for _ in range(30):
            tabs = [tab for tab in self.event_tabs() if tab[0] not in visited]
            if tabs:
                title, button = tabs[0]
                logger.info(f'Event tab with a red dot: {title}')
                visited.add(title)
                self.event_tab_open(title, button)
                claimed += self.event_claim_tab()
                # Events whose rewards are not 领取 buttons
                if '侦查' in title:
                    claimed += self.survey_claim()
                continue
            if not self.event_tab_list_scroll():
                break
            self.device.screenshot()
        logger.attr('EventClaimed', claimed)
        return claimed
