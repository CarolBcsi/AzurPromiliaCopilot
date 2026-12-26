"""
Limited-time events with a reward the claim sweep of Freebies could not take, config/<config>.event_waits.json:

    {"version": 1, "tabs": {"栗栗花的大计划":
        {"end": 1799092740, "since": "2026-12-24", "day": "2026-12-25", "told": 3}}}

The tab kept its red dot after everything on it was claimed. On the first day the dot may only say that the event is
new, from the second day on (`since` before `day`, the last day it was seen) something in the event waits to be done.
`end` is read off the countdown of the tab, without one the event is permanent and nothing is lost. `told` is the number
of days before the end at which the player got the last message. Events that the data does not know yet are kept by the
title of their tab.
"""
import difflib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from alasio.base.timer import getnow

from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from tasks.event.keywords import GameEvent
from tasks.event.record import SERVER_TZ, event_records

# Days before the end at which the player is told, one message each
TELL_DAYS = (1, 3)
# GameEvent.type -> the task that plays such events when it is on
EVENT_TYPE_DELIVERY = 30
PLAYED_BY = {EVENT_TYPE_DELIVERY: 'Freebies', 60: 'EventSim', 100: 'Dungeon', 110: 'Training'}
# A countdown that differs by more is of another event, a later one with the same name (星芒预演)
SAME_END = timedelta(days=1)
# The title of an event the data does not know, read a little differently, with the same end: the same event
SAME_TITLE = 0.6
SAME_HOUR = timedelta(hours=1)


@dataclass
class EventWait:
    key: str
    # As the game names it, in the language of the message
    event: 'GameEvent | None'
    end: datetime
    # The task that would play it, but is off. '' if APC has none
    task: str
    told: int
    # The deliveries APC leaves to the player, `wait` of tasks/event/delivery.py
    deliveries: dict = field(default_factory=dict)

    def name(self, lang):
        return self.event.text(lang) if self.event is not None else self.key

    def days_left(self, now=None):
        """
        Returns:
            int: Days until the end, a part of a day counts as one
        """
        left = self.end - (now or getnow())
        return -(-left // timedelta(days=1))


def waits_file(config):
    return ConfigFile(config, 'event_waits')


def event_tabs(config):
    """
    Returns:
        dict[str, dict]: Tab to its record, {} without a file
    """
    file = waits_file(config)
    if config.is_template_config or not file.exists():
        return {}
    return file.load().get('tabs', {})


def tab_key(title, end, tabs):
    """
    Args:
        title (str): As read
        end (datetime | None):
        tabs (dict[str, dict]): The tabs known

    Returns:
        str: Its key
    """
    event = GameEvent.find_ocr(title)
    if event is not None:
        return event.cn
    if end is not None:
        for key, tab in tabs.items():
            if abs(tab.get('end', 0) - end.timestamp()) <= SAME_HOUR.total_seconds() \
                    and difflib.SequenceMatcher(None, key, title).ratio() >= SAME_TITLE:
                return key
    return title


def event_tabs_seen(config, seen, now=None):
    """
    Keep what a sweep over the tabs with a red dot found. A tab without its dot after it stays as it was, with a `day`
    that is past.

    Args:
        config (Config):
        seen (list[tuple[str, datetime | None]]): Tabs that kept their dot: the title, and the end of the event if read
        now (datetime): Default now
    """
    if config.is_template_config:
        return
    now = now or getnow()
    today = server_day(now)
    tabs = {key: tab for key, tab in event_tabs(config).items() if (tab.get('end') or 0) > now.timestamp()}
    for title, end in seen:
        key = tab_key(title, end, tabs)
        tab = tabs.get(key, {})
        if end is None:
            if not tab:
                continue
            # Its countdown was missed this time
            end = datetime.fromtimestamp(tab['end'], tz=SERVER_TZ)
        elif abs(tab.get('end', 0) - end.timestamp()) > SAME_END.total_seconds():
            tab = {}
        tabs[key] = {**tab, 'since': tab.get('since') or today, 'end': int(end.timestamp()), 'day': today}
    waits_file(config).save({'tabs': tabs})


def event_tab_told(config, wait, days):
    """
    Args:
        config (Config):
        wait (EventWait):
        days (int): One of TELL_DAYS
    """
    tabs = event_tabs(config)
    tabs.setdefault(wait.key, {})['told'] = days
    waits_file(config).save({'tabs': tabs})


def event_waits(config, tabs, day, now=None):
    """
    Args:
        config (Config):
        tabs (dict[str, dict]): From event_tabs()
        day (str): Seen on this game day at the earliest
        now (datetime): Default now

    Returns:
        list[EventWait]: Events with a reward that APC does not play for, the first to end in front
    """
    now = now or getnow()
    out = []
    for key, tab in tabs.items():
        end = datetime.fromtimestamp(tab.get('end') or 0, tz=SERVER_TZ)
        if end <= now or (tab.get('day') or '') < day or not (tab.get('since') or '9') < tab['day']:
            continue
        event = GameEvent.find_ocr(key)
        task = PLAYED_BY.get(event.type, '') if event is not None else ''
        deliveries = {}
        if task and event_task_on(config, task):
            if event.type == EVENT_TYPE_DELIVERY:
                # It keeps the dot for a delivery that lacks its items as well
                wait = event_records(config).get(str(event.id), {}).get('wait') or {}
                deliveries = {ident: row for ident, row in wait.items() if row.get('open')}
            if not deliveries:
                continue
            task = ''
        out.append(EventWait(key, event, end, task, tab.get('told') or 0, deliveries))
    return sorted(out, key=lambda wait: wait.end)


def event_task_on(config, task):
    """
    Returns:
        bool: If the task runs, and plays the events
    """
    if not config.cross_get(task, 'Scheduler', 'Enable', default=False):
        return False
    if task == 'Freebies':
        return config.cross_get('Freebies', 'Freebies', 'EventDelivery', default=True)
    return task != 'Dungeon' or config.cross_get('Dungeon', 'Dungeon', 'EventStage', default='bonus') != 'skip'


def event_waits_due(waits, now=None):
    """
    Args:
        waits (list[EventWait]):
        now (datetime): Default now

    Returns:
        list[tuple[EventWait, int]]: Those to tell the player now, and the number of TELL_DAYS it is for
    """
    out = []
    for wait in waits:
        left = wait.end - (now or getnow())
        days = next((n for n in TELL_DAYS if left <= timedelta(days=n)), None)
        if days is not None and (not wait.told or days < wait.told):
            out.append((wait, days))
    return out
