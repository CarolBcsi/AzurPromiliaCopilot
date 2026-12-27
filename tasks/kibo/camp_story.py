"""
Kibo camps that stand only from a step of the main story on: appearCond of the scene (RouteTarget.appear), 102 camps of
新芽山谷 from 约定的夙愿之星 and 10 of 弗利斯城邦 from 风暴阴霾之下. 磐甲兽 and eight others live at such camps only.

How far the story is may not be known, or was read long ago. So a camp is closed only while nothing ever showed at a
camp of the same condition: then the ones the story says no to are left out, and where the story does not tell, a few
visits a day have to do.

    story = CampStory.for_config(config)
    stops = story.open(stops)       # and a line that names the quest
"""
import math
import os
import time
from functools import lru_cache

from alasio.logger import logger

from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from tasks.kibo.catch_record import KiboCatchRecord
from tasks.kibo.high import SPOT_KEY
from tasks.kibo.target import KIBO_PLANES, NEAR_CAMPS, SPOT_LINK, KiboSpotLog, _camps
from tasks.story.keywords import Quest
from tasks.story.progress import STORY_FILE, story_condition
from tasks.world.keywords import WorldBoss

# Empty places of a condition since 04:00 that close all others of it until the next: where the story does not tell, and
# where it said no longer than DAY ago. The player may have gone on by hand since
UNKNOWN_VISITS = 2
OLD_VISITS = 1
DAY = 86400


@lru_cache(maxsize=None)
def camp_conditions(plane):
    """
    Returns:
        tuple[tuple[tuple[float, float], str], ...]: Place and condition of each kibo camp, '' for none
    """
    return tuple((tuple(camp.target.position), camp.target.appear) for camp in _camps(plane))


def conditions_at(plane, position, metres=SPOT_LINK):
    """
    Returns:
        set[str]: Conditions of the camps within so many metres, with '' if one of them has none
    """
    return {condition for place, condition in camp_conditions(plane) if math.dist(place, position) <= metres}


def condition_at(plane, position, metres=SPOT_LINK):
    """
    Returns:
        str: The one condition all camps there have, '' if none or not the same
    """
    conditions = conditions_at(plane, position, metres)
    return conditions.pop() if len(conditions) == 1 else ''


@lru_cache(maxsize=None)
def condition_species():
    """
    Returns:
        dict[str, frozenset[int]]: Condition -> KiboSpecies ids that can be star-linked nowhere without it: a catch of
            one proves it
    """
    where = {}
    for plane in KIBO_PLANES:
        for camp in _camps(plane):
            for species in camp.species:
                where.setdefault(species, set()).add(camp.target.appear)
    bosses = {boss.pet for boss in WorldBoss.all()}
    out = {}
    for species, conditions in where.items():
        if len(conditions) == 1 and species not in bosses:
            out.setdefault(*conditions, set()).add(species)
    return {condition: frozenset(species) for condition, species in out.items() if condition}


def quest_name(condition):
    """
    Returns:
        str: Name of the main quest of a condition, e.g. '约定的夙愿之星'
    """
    parts = condition.split('#')
    quest = Quest.instances.get(int(parts[1])) if len(parts) > 1 and parts[1].isdigit() else None
    return quest.cn if quest is not None else condition


class CampStory:
    def __init__(self, done, visits=(), counts=None, fresh=True, now=None):
        """
        Args:
            done (callable): Condition -> True / False / None if not known, story_condition()
            visits (iterable[tuple]): (plane, position, if a kibo was ever seen there, time of the last visit)
            counts (dict[int, int]): KiboSpecies id -> star-link catches
            fresh (bool): If the story was read within DAY
        """
        self.done = done
        self.fresh = fresh
        self.shown = {condition for condition, species in condition_species().items()
                      if any((counts or {}).get(s) for s in species)}
        # Condition -> places that were empty today
        self.empty = {}
        today = server_day(time.time() if now is None else now)
        for plane, position, found, last in visits:
            if found:
                # A plate shows from the next camp too
                self.shown.add(condition_at(plane, position, NEAR_CAMPS))
            elif server_day(last) == today and (condition := condition_at(plane, position)):
                self.empty[condition] = self.empty.get(condition, 0) + 1

    @classmethod
    def for_config(cls, config, now=None):
        if getattr(config, 'is_template_config', False):
            return cls(lambda condition: None)
        now = time.time() if now is None else now
        file = ConfigFile(config, STORY_FILE)
        fresh = file.exists() and now - os.path.getmtime(file.file) < DAY
        counts = KiboCatchRecord.for_config(config).counts
        return cls(story_condition(config), visits=list(_visits(config, now)), counts=counts, fresh=fresh, now=now)

    def is_closed(self, condition):
        """
        Args:
            condition (str): Of a camp, '' for none

        Returns:
            bool: If its camps are not worth a visit now
        """
        if not condition or condition in self.shown:
            return False
        done = self.done(condition)
        if done:
            return False
        if done is False and self.fresh:
            return True
        return self.empty.get(condition, 0) >= (UNKNOWN_VISITS if done is None else OLD_VISITS)

    def open(self, spots, tell=True):
        """
        Args:
            spots (iterable[FarmSpot | RouteTarget]): Camps, or several close together
            tell (bool): Name what is left out in the log

        Returns:
            list: Without those whose camps wait for a quest
        """
        out, left = [], {}
        for spot in spots:
            condition = '' if spot.kind == 'boss' else condition_at(spot.plane, spot.position)
            if self.is_closed(condition):
                left[condition] = left.get(condition, 0) + 1
            else:
                out.append(spot)
        for condition, count in left.items() if tell else ():
            name = quest_name(condition)
            why = ('剧情还没到', 'the story is not there yet') if self.done(condition) is False else (
                '不知道剧情到哪了，今天去过的都是空的',
                'how far the story is is not known, those visited today were empty')
            logger.info(f'主线「{name}」之后才有奇波的营地 {count} 处，先不去：{why[0]} / '
                        f'{count} camps that stand only from the main quest {name} on are left out: {why[1]}')
        return out


def _visits(config, now):
    """
    Yields:
        tuple: See CampStory, of KiboCollect, the farm and KiboCatch, without the empty visits these forget
            (forget_high())
    """
    from tasks.kibo.farm import FarmState
    for name in ('kibo_collect', 'kibo_farm'):
        state = FarmState(ConfigFile(config, name), now=now)
        for key, (_, found) in state.learned.items():
            if spot := SPOT_KEY.match(key):
                yield int(spot[1]), (int(spot[2]), int(spot[3])), bool(found), state.looked.get(key, 0.)
    for key, entry in KiboSpotLog.for_config(config).spots.items():
        found = entry.get('sighted') or entry.get('seen') or entry.get('caught')
        last = entry.get('visit_time', 0) if entry.get('visits') else 0
        yield int(key.split(':')[0]), tuple(entry['position']), bool(found), float(last)
