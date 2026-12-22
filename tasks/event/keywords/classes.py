from dataclasses import dataclass
from typing import ClassVar, Tuple

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class GameEvent(Keyword):
    """A tab of the events page (game_events), named as the tab"""
    instances: ClassVar = {}

    # What kind of event it is, every kind has its own page: 100 stages with daily bonus claims (祖灵战歌),
    # 30 deliveries, one a day (栗栗花的大计划), 130 奇波侦查队, 60 a story with a training plan, ...
    type: int
    # Currency id of the points it gives, 0 if none
    points: int = 0


@dataclass(repr=False, eq=False)
class EventStage(Keyword):
    """A stage of an event of type 100 (repeat_event_level), e.g. 灵奏之章"""
    instances: ClassVar = {}

    event: int
    # Place in the chain, from 1: a stage opens when the one before it is cleared
    index: int
    dungeon_id: int
    # Level of its enemies
    level: int
    # 原初之流 (Currency 3) charged when claiming its chest, the first claim is free
    stamina: int
    # Points one claim gives, and what the first `bonus_claims` claims of a day give on top
    points: int
    bonus: int
    bonus_claims: int
    # What a claim shows: ((table, id, amount), ...)
    rewards: Tuple[tuple, ...] = ()
    # Elements of the enemies (Element ids), the strongest kind first, without repeats
    enemy_elements: Tuple[int, ...] = ()


@dataclass(repr=False, eq=False)
class EventClears(Keyword):
    """A reward of an event of type 100 for a number of runs won, named by its task text"""
    instances: ClassVar = {}

    event: int
    clears: int
    reward: Tuple[tuple, ...]


@dataclass(repr=False, eq=False)
class EventDelivery(Keyword):
    """A delivery of an event of type 30 (game_events_subitem), named by its card, e.g. 任务1"""
    instances: ClassVar = {}

    event: int
    # Opens on this day of the event, from 1
    day: int
    # ((table, id, amount), ...)
    items: Tuple[tuple, ...]
    reward: Tuple[tuple, ...]
