"""
The deliveries of an event of type 30 (栗栗花的大计划): one opens every day, each takes a few homestead materials and
gives a reward. The page of the event has them as tabs I to VII at its right side, with a mark for what was handed in
and a lock for what is not open yet. A delivery stays open until the event ends, nothing is lost by a day without one
(live 12-26: three were handed in on the third day).

Before the first one the event wants its quest done, a talk with 栗栗花 in the homestead: 前往查看 leads to the quest
log instead of the page until then.

What is handed in: raw materials of the homestead only, and none that the growth plan or a task of the homestead is
short of. The rest is told to the player.

`delivered`, `handed`, `wait` and `talk` in the record of the event (tasks/event/record.py):

    "delivered": [101, 102],                              # done, as the page shows it
    "handed": {"day": "2026-12-26", "ids": [101, 102]},   # by APC on that day
    "wait": {"107": {"open": false, "why": "short", "items": {"common_item:360004": 5}}}
    "talk": "2026-12-26"                                  # the game got stuck in the talk, no other try on that day
"""
import re
from datetime import timedelta

import numpy as np
from alasio.base.timer import Timer, getnow
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CANCEL
from assets.event.delivery.asset import DELIVERY_CHECK, DELIVERY_DONE, DELIVERY_GOTO, DELIVERY_LOCK, DELIVERY_SUBMIT
from assets.freebies.asset import EVENT_CHECK
from module.base.button import ClickButton
from module.base.server_day import server_day
from module.exception import GameStuckError, GameTooManyClickError
from module.ocr.ocr import Ocr
from tasks.base.page import page_quest
from tasks.event.keywords import EventDelivery, GameEvent
from tasks.event.page import EventPage, event_end, time_left
from tasks.event.record import event_record_set, event_records, event_window
from tasks.event.waiting import EVENT_TYPE_DELIVERY, event_tabs_seen
from tasks.home.needs import needs_key, needs_load, needs_ref, needs_save
from tasks.item.keywords import resolve_item
from tasks.planner.model import plan_load

# 剩余：09日19时 below the title of the page
OCR_DELIVERY_LEFT = Ocr((860, 212, 1080, 238), name='OCR_DELIVERY_LEFT')
# 5/5 below the icons of the items
OCR_DELIVERY_COUNTS = Ocr((700, 560, 1100, 587), name='OCR_DELIVERY_COUNTS')
RE_COUNT = re.compile(r'(\d+)/(\d+)')
# The list of the quest log
OCR_QUEST_LIST = Ocr((80, 88, 400, 570), name='OCR_QUEST_LIST')
# The card with the reward and the items, it changes with the tab
DELIVERY_CARD = ClickButton((700, 340, 1090, 645), name='DELIVERY_CARD')
# Middle of the first tab and the distance to the next one. The mark sits 7 px below the middle, the lock 3 px above
DELIVERY_TAB_Y = 138
DELIVERY_TAB_STEP = 65.3
# Left end of a tab, plain colour. The opened tab is golden there (saturation 110, a locked one 70), the others are
# grey or beige (42)
DELIVERY_TAB_PLAIN = (1146, 1154)
DELIVERY_TAB_GOLDEN = 56

OPEN, LOCKED, DONE = 'open', 'locked', 'done'
# Item types that may be handed in: wood and fibre, stone, hides, ore, crops, eggs and milk, wild fruits, seasonings.
# What a station makes of them (boards, ingots, cloth, dishes) costs its time, all else is not of the homestead
MATERIAL_TYPES = (300, 301, 302, 303, 305, 308, 355, 360)
# What a task of the homestead waits for is handed in after all in the last days: the orders go on, the event does not
KEEP_UNTIL = timedelta(days=2)


def event_deliveries(event):
    """
    Args:
        event (GameEvent):

    Returns:
        list[EventDelivery]: In the order of the tabs
    """
    return sorted((d for d in EventDelivery.instances.values() if d.event == event.id), key=lambda d: d.day)


def delivery_due(config, event, now=None):
    """
    Args:
        config (Config):
        event (GameEvent):
        now (datetime): Default now

    Returns:
        bool: If a delivery that is open by now was not handed in, as far as the start of the event is known
    """
    now = now or getnow()
    start, end = event_window(config, event.id)
    if start is None or now < start or end is not None and now > end:
        return False
    day = (now - start) // timedelta(days=1) + 1
    delivered = event_records(config).get(str(event.id), {}).get('delivered', ())
    return any(d.day <= day and d.id not in delivered for d in event_deliveries(event))


def delivery_kept(config, delivery, end=None, now=None):
    """
    Args:
        config (Config):
        delivery (EventDelivery):
        end (datetime | None): Of the event
        now (datetime): Default now

    Returns:
        tuple[str, dict[tuple[str, int], int]]: '' if it may be handed in. 'goods' with the items that are no raw
            material of the homestead, 'kept' with those another task waits for
    """
    goods = {}
    for table, ident, amount in delivery.items:
        item = resolve_item((table, ident))
        if table != 'common_item' or item is None or item.type not in MATERIAL_TYPES:
            goods[(table, ident)] = amount
    if goods:
        return 'goods', goods
    waited = {}
    if end is None or end - (now or getnow()) > KEEP_UNTIL:
        waited = needs_load(config, without=NEEDS_SOURCE)
    plan = plan_load(config)
    kept = {}
    for table, ident, amount in delivery.items:
        planned = sum(need.amount for need in plan.needs if tuple(need.item[:2]) == (table, ident)) if plan else 0
        if (table, ident) in waited or planned and plan.stock.get((table, ident), 0) - amount < planned:
            kept[(table, ident)] = amount
    return ('kept' if kept else ''), kept


# The part of the events in config/<config>.needs.json
NEEDS_SOURCE = 'event'


def delivery_needs(config, now=None):
    """
    Writes what the deliveries of the running events are short of, for the tasks that gather and buy.
    """
    if config.is_template_config:
        return
    now = now or getnow()
    short = {}
    for ident, record in event_records(config).items():
        _, end = event_window(config, int(ident))
        if end is None or now > end:
            continue
        for wait in (record.get('wait') or {}).values():
            if wait.get('why') == 'short':
                for key, amount in wait['items'].items():
                    ref = needs_ref(key)
                    short[ref] = short.get(ref, 0) + amount
    if short != needs_load(config, only=NEEDS_SOURCE):
        needs_save(config, NEEDS_SOURCE, short)


def delivery_needs_clear(config):
    """
    Nothing is gathered or bought for the deliveries when APC does not hand them in.
    """
    if needs_load(config, only=NEEDS_SOURCE):
        needs_save(config, NEEDS_SOURCE, {})


class EventDeliver(EventPage):
    # When the opened event ends
    delivery_end = None
    # 提交 did nothing in this visit: it is not tapped again
    delivery_stuck = False

    """
    The page
    """

    def is_delivery_page(self):
        # Not by its X as well: white on a bright picture, 0.71 (live 12-26)
        return self.appear(DELIVERY_CHECK)

    @staticmethod
    def delivery_tab(index):
        y = round(DELIVERY_TAB_Y + index * DELIVERY_TAB_STEP)
        return ClickButton((1150, y - 16, 1186, y + 16), name=f'DELIVERY_TAB_{index + 1}')

    def delivery_marks(self, count):
        """
        Args:
            count (int): Tabs of the page

        Returns:
            list[str]: DONE, LOCKED or OPEN of every tab
        """
        marks = [OPEN] * count
        for asset, mark in ((DELIVERY_DONE, DONE), (DELIVERY_LOCK, LOCKED)):
            for button in self.match_multi(asset, search=None):
                index = round(((button.area[1] + button.area[3]) / 2 - DELIVERY_TAB_Y) / DELIVERY_TAB_STEP)
                if 0 <= index < count:
                    marks[index] = mark
        return marks

    def delivery_marks_read(self, count):
        """
        Returns:
            list[str] | None: The same in two pictures in a row, None if the page is not there
        """
        last = None
        for _ in self.loop(skip_first=False, timeout=10):
            if self.handle_reward() or not self.is_delivery_page():
                last = None
                continue
            marks = self.delivery_marks(count)
            if marks == last:
                return marks
            last = marks
        return None

    def is_delivery_opened(self, index):
        """
        Returns:
            bool: If this tab is the opened one, by its colour
        """
        y = round(DELIVERY_TAB_Y + index * DELIVERY_TAB_STEP)
        x1, x2 = DELIVERY_TAB_PLAIN
        pixels = self.image_crop((x1, y - 14, x2, y + 6), copy=False).astype(np.float32)
        high = pixels.max(axis=2)
        return float(((high - pixels.min(axis=2)) / np.maximum(high, 1)).mean()) * 255 > DELIVERY_TAB_GOLDEN

    def delivery_open(self, index):
        """
        Returns:
            bool: If the tab is opened

        Pages:
            in, out: The hand-in page
        """
        tab = self.delivery_tab(index)
        self.interval_clear(tab)
        for _ in self.loop(skip_first=False, timeout=10):
            if self.handle_reward() or not self.is_delivery_page():
                continue
            if self.is_delivery_opened(index):
                self.wait_until_stable(DELIVERY_CARD, timeout=Timer(3, count=6))
                return True
            self.click_interval(tab, interval=2)
        logger.warning(f'{tab} did not open')
        return False

    def delivery_counts_seen(self):
        """
        Returns:
            list[tuple[int, int]]: (have, need) below the items of the card, from left to right
        """
        rows = sorted(OCR_DELIVERY_COUNTS.detect_and_ocr(self.device.image), key=lambda r: r.box[0])
        return [(int(m[1]), int(m[2])) for r in rows for m in RE_COUNT.finditer(r.ocr_text.replace(' ', ''))]

    def delivery_counts(self, delivery):
        """
        Returns:
            list[int] | None: What the bag has of its items, no more than what is asked. None if the card does not show
                the amounts of the data
        """
        want = [amount for _, _, amount in delivery.items]
        last = None
        for _ in self.loop(skip_first=False, timeout=5):
            counts = self.delivery_counts_seen()
            if counts and counts == last and [need for _, need in counts] == want:
                return [have for have, _ in counts]
            last = counts
        logger.warning(f'The card of {delivery.cn} asks for {last}, the data for {want}')
        return None

    def delivery_submit(self, index, count):
        """
        提交 of the opened tab. It takes the items without a question, only 珍惜品质道具 get one: answered with 取消.

        Returns:
            str: DONE if the tab has its mark afterwards, the page goes on to the next open one by itself. 'asked', or
                'unread' if nothing came of it

        Pages:
            in, out: The hand-in page
        """
        self.claims_forget(DELIVERY_SUBMIT)
        self.interval_clear(DELIVERY_SUBMIT)
        asked = False
        for _ in self.loop(skip_first=False, timeout=25):
            if self.handle_popup_cancel():
                asked = True
                continue
            if self.handle_reward() or self.appear(POPUP_CANCEL) or not self.is_delivery_page():
                continue
            if self.delivery_marks(count)[index] == DONE:
                return DONE
            if asked:
                logger.warning('The game asks before it takes these items, left to the player')
                # The question proves that 提交 took, it does not count as a button without effect
                self.device.click_record_remove(DELIVERY_SUBMIT)
                self.device.click_record_remove(POPUP_CANCEL)
                return 'asked'
            # Never the button of the tab the page went on to
            if self.is_delivery_opened(index):
                self.appear_then_click(DELIVERY_SUBMIT, interval=6)
        logger.warning(f'{self.delivery_tab(index)} was not handed in')
        self.delivery_stuck = True
        return 'unread'

    """
    The event
    """

    def event_deliver_enter(self, event):
        """
        From the tab of the event through 前往查看.

        Returns:
            str: 'page', 'quest' if the quest of the event comes first, '' if neither opened

        Pages:
            in: page_event with the tab on screen
            out: The hand-in page, page_quest, or page_event
        """
        settled = Timer(1, count=2)
        for _ in self.loop(skip_first=False, timeout=30):
            if self.handle_guide_bubble() or self.handle_reward():
                settled.clear()
                continue
            if self.is_delivery_page():
                if settled.start().reached():
                    return 'page'
                continue
            settled.clear()
            if self.ui_page_appear(page_quest):
                return 'quest'
            if self.appear(EVENT_CHECK):
                tab = self.event_tab_find(event)
                if tab is None:
                    if not self.event_tab_show(event):
                        return ''
                elif not tab[1]:
                    self.click_interval(tab[0], interval=2)
                else:
                    self.appear_then_click(DELIVERY_GOTO, interval=4)
        logger.warning(f'The page of {event.cn} did not open')
        return ''

    def event_deliver_quest(self, event):
        """
        The quest of the event, a talk in the homestead.

        Returns:
            bool: If the talk took place

        Pages:
            in: page_quest
            out: Any
        """
        from tasks.story.event_story import match_event_quest
        names = [r.ocr_text for r in OCR_QUEST_LIST.detect_and_ocr(self.device.image)]
        quest = next((q for q in map(match_event_quest, names) if q is not None and q.id == event.quest), None)
        if quest is None:
            # The quest that opens the event, of the main story
            logger.info(f'{event.cn} is not open for this account yet, the quest log shows {names}')
            return False
        if event_records(self.config).get(str(event.id), {}).get('talk') == server_day():
            logger.warning(f'The game got stuck in the talk of {quest.cn} today, the next try is tomorrow')
            return False
        from tasks.event.talk import EventTalk
        wait = {'0': {'open': True, 'why': 'talk', 'items': {}}}
        try:
            if EventTalk(self.config, self.device).event_talk(quest):
                return True
        except (GameStuckError, GameTooManyClickError):
            # The task runs again after the restart. Not the talk: a scene that is played has 20 minutes to end
            event_record_set(self.config, event.id, talk=server_day(), wait=wait)
            raise
        event_record_set(self.config, event.id, wait=wait)
        return False

    def event_deliver_page(self, event):
        """
        Hand in what is open, complete and may go. Reads what the others are short of, before they open.

        Returns:
            bool: If the page was read

        Pages:
            in, out: The hand-in page
        """
        deliveries = event_deliveries(event)
        marks = self.delivery_marks_read(len(deliveries))
        if marks is None:
            logger.warning(f'The tabs of {event.cn} were not read')
            return False
        logger.attr('Deliveries', marks)
        left = time_left(OCR_DELIVERY_LEFT.ocr_single_line(self.device.image))
        if left is not None:
            self.delivery_end = event_end(left)
            event_record_set(self.config, event.id, end=int(self.delivery_end.timestamp()),
                             seen=int(getnow().timestamp()))
        delivered = [d.id for d, mark in zip(deliveries, marks) if mark == DONE]
        event_record_set(self.config, event.id, delivered=delivered)
        handed, wait = [], {}
        self.delivery_stuck = False
        for index, (delivery, mark) in enumerate(zip(deliveries, marks)):
            if mark == DONE:
                continue
            why, items = self.event_deliver_one(index, delivery, mark, len(deliveries))
            if why == DONE:
                handed.append(delivery.id)
                delivered.append(delivery.id)
                # At once: the home loop gives the items it kept for this one free again
                event_record_set(self.config, event.id, delivered=sorted(delivered))
                self.event_handed(event, handed)
            elif why:
                wait[str(delivery.id)] = {'open': mark == OPEN, 'why': why,
                                          'items': {needs_key(ref): n for ref, n in items.items()}}
        event_record_set(self.config, event.id, wait=wait)
        logger.attr('DeliveriesHandedIn', handed)
        logger.attr('DeliveriesWaiting', wait)
        return True

    def event_deliver_one(self, index, delivery, mark, count):
        """
        Returns:
            tuple[str, dict]: DONE if it was handed in, '' if it only is not open yet, else why it waits, and for which
                items: 'short', see delivery_kept() and delivery_submit()
        """
        if not self.delivery_open(index):
            return 'unread', {}
        have = self.delivery_counts(delivery)
        if have is None:
            return 'unread', {}
        short = {(table, ident): amount - n for (table, ident, amount), n in zip(delivery.items, have) if n < amount}
        if short:
            logger.info(f'{delivery.cn} is short of {short}')
            return 'short', short
        if mark == LOCKED:
            return '', {}
        why, items = delivery_kept(self.config, delivery, self.delivery_end)
        if why:
            logger.info(f'{delivery.cn} waits, {why}: {items}')
            return why, items
        if self.delivery_stuck:
            return 'unread', {}
        result = self.delivery_submit(index, count)
        if result == DONE:
            logger.info(f'Handed in {delivery.cn}: {delivery.items}')
        return result, {}

    def event_handed(self, event, ids):
        """
        Keeps what went in today for the daily report, together with an earlier run of the day.
        """
        old = event_records(self.config).get(str(event.id), {}).get('handed') or {}
        before = old.get('ids', []) if old.get('day') == server_day() else []
        event_record_set(self.config, event.id, handed={
            'day': server_day(), 'ids': before + [ident for ident in ids if ident not in before]})

    def event_deliver(self, event):
        """
        Returns:
            bool: If the deliveries of the event were looked at

        Pages:
            in: Any
            out: Any
        """
        logger.hr(f'Event deliveries: {event.cn}', level=2)
        self.delivery_end = None
        if not self.event_tab_enter(event):
            return False
        page = self.event_deliver_enter(event)
        if page == 'quest':
            if not self.event_deliver_quest(event) or not self.event_tab_enter(event):
                return False
            page = self.event_deliver_enter(event)
        return page == 'page' and self.event_deliver_page(event)

    def event_deliver_all(self, dotted=()):
        """
        Args:
            dotted (set[int]): Events whose tab has its red dot. The others are opened if a delivery is left by the
                record: one that lacks its items may show no dot

        Pages:
            in: Any
            out: page_main
        """
        for event in GameEvent.all():
            if event.type != EVENT_TYPE_DELIVERY or not (event.id in dotted or delivery_due(self.config, event)):
                continue
            if self.event_deliver(event) and self.delivery_end is not None:
                wait = event_records(self.config).get(str(event.id), {}).get('wait') or {}
                if any(row['open'] for row in wait.values()):
                    # The player is told before the event ends, see tasks/event/waiting.py
                    event_tabs_seen(self.config, [(event.cn, self.delivery_end)])
            self.ui_goto_main()
        delivery_needs(self.config)
