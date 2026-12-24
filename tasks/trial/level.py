"""
地图等级 (世界难度, system_unlock 311): the level of the wild world of a map, chosen per map on the big map.

The button at the top left of the big map shows the map's level (I 初之星溯 Lv.1-Lv.50); a tap opens the level page:
the levels on a wave, the selected one in the big orb in the middle with its name under it, its enemy levels, the
wild kibo aptitude, the mutation factors it adds. Arrows at the left and right edges select the level before / after;
the bottom shows 启用该难度 for another level (a tap switches at once, no question, back to the big map with a
"星脉 I 沉寂" swirl) or the grey text 当前地图等级 for the level the map is at (live 12-18).

A level opens with a trial of 群星的试炼 (tasks/trial/trial.py) and finishing the trial puts the map at the new level
by itself: ·一 set 新芽山谷 to II, ·二 to III (live 12-18). The trials only open levels; which one a map stays at is the
player's choice: higher levels raise the wild enemies (新芽山谷 III: Lv.50-80, its field bosses +20 levels) and add 12
kibo species to 新芽山谷 (world_difficulty_city addPet), with better wild aptitude and drops.

A level held for a while (KiboCatch's CodexHunt goes to II for the new species) is written down before the switch
(config/<config>.map_level.json, the level to go back to) and taken back by map_level_restore(), which the restart
after a crash also calls: a run never leaves a map at a level it chose for itself.

    level = self.map_level_get(100000)       # 1, 0 if not readable (a level without a template, the button locked)
    self.map_level_set(100000, 2)
    with self.map_level_hold(100000, 2):     # II for the hunt, the level before afterwards, also on an error
        ...
"""
from contextlib import contextmanager

from alasio.logger import logger

from assets.map.bigmap.asset import BIGMAP_GOTO_WORLD
from assets.trial.asset import (
    GUIDE_MAP_LEVEL, GUIDE_OPEN_MAP, LEVEL_CURRENT, LEVEL_ENABLE, LEVEL_INTRO, LEVEL_PAGE_1, LEVEL_PAGE_2,
    LEVEL_PAGE_3, MAP_LEVEL_1, MAP_LEVEL_2, MAP_LEVEL_3)
from module.base.button import ClickButton
from module.config.config_file import ConfigFile
from tasks.map.bigmap.bigmap import BigMap

# world_difficulty_city (client 1.0.1, resources 35102512): the levels of a map, (lowest enemy, highest enemy, the
# quest of 群星的试炼 that opens it). 弗利斯城邦 starts at II
MAP_LEVELS = {
    100000: {
        1: (1, 50, 0),
        2: (35, 70, 400201),
        3: (50, 80, 400202),
        4: (60, 90, 400203),
        5: (68, 98, 400204),
        6: (74, 100, 400205),
        7: (79, 100, 400206),
    },
    101000: {
        2: (45, 70, 400201),
        3: (60, 80, 400202),
        4: (70, 90, 400203),
        5: (78, 98, 400204),
        6: (82, 100, 400205),
        7: (86, 100, 400206),
    },
}
# Taps on 启用 that may do nothing before the level is given up
LEVEL_TAPS = 5
# Kibo species a map has from a level on (world_difficulty_city addPet): 新芽山谷 from II, the same 12 at every level
MAP_LEVEL_SPECIES = {
    (100000, 2): (500004, 500048, 500116, 500068, 500039, 500128, 500149, 500370, 500367, 500085, 500355, 500209),
}
# Templates of the levels: on the big map's button, and under the orb of the level page. Levels IV-VII open at 星识
# 70+ and have none yet: read as 0
MAP_LEVEL_BUTTON = {1: MAP_LEVEL_1, 2: MAP_LEVEL_2, 3: MAP_LEVEL_3}
LEVEL_PAGE = {1: LEVEL_PAGE_1, 2: LEVEL_PAGE_2, 3: LEVEL_PAGE_3}
# The arrows of the level page, the level before / after the selected one
LEVEL_PREV = ClickButton((18, 380, 66, 428), name='LEVEL_PREV')
LEVEL_NEXT = ClickButton((1212, 380, 1260, 428), name='LEVEL_NEXT')
# The X at the top right of the level page
LEVEL_CLOSE = ClickButton((1216, 18, 1256, 58), name='LEVEL_CLOSE')
# Roman numerals of the levels, for logs
NUMERALS = ('', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII')


def level_name(level):
    return NUMERALS[level] if 0 < level < len(NUMERALS) else str(level)


def map_level_species(plane, level):
    """
    Returns:
        set[int]: KiboSpecies ids a map has at this level and not at its lowest
    """
    out = set()
    for (p, start), species in MAP_LEVEL_SPECIES.items():
        if p == plane and level >= start:
            out.update(species)
    return out


class MapLevelRecord:
    """
    config/<config>.map_level.json, {"restore": {"100000": 1}}: the levels to put the maps back to
    """

    def __init__(self, config):
        self.file = ConfigFile(config, 'map_level')

    def pending(self):
        """
        Returns:
            dict[int, int]: plane -> level to go back to
        """
        if not self.file.exists():
            return {}
        data = self.file.load()
        return {int(plane): int(level) for plane, level in data.get('restore', {}).items()}

    def set(self, plane, level):
        restore = self.pending()
        restore[int(plane)] = int(level)
        self.file.save({'restore': {str(p): v for p, v in restore.items()}})

    def clear(self, plane):
        restore = self.pending()
        if restore.pop(int(plane), None) is not None:
            self.file.save({'restore': {str(p): v for p, v in restore.items()}})


class MapLevel(BigMap):
    def handle_level_guide(self):
        """
        The guide of the first trial: 点击打开地图 at the minimap, 点击地图等级按钮 on the big map, then the intro
        page 地图等级, closed by 关闭

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(GUIDE_OPEN_MAP, interval=3):
            return True
        if self.appear_then_click(GUIDE_MAP_LEVEL, interval=3):
            return True
        if self.appear_then_click(LEVEL_INTRO, interval=3):
            return True
        return False

    def ui_additional(self):
        if self.handle_level_guide():
            return True
        return super().ui_additional()

    def map_level_button(self):
        """
        Returns:
            int: Level on the big map's button, 0 if none of the known ones

        Pages:
            in: page_bigmap
        """
        for level, asset in MAP_LEVEL_BUTTON.items():
            if self.appear(asset):
                return level
        return 0

    def map_level_selected(self):
        """
        Returns:
            int: Level selected on the level page, 0 if none of the known ones or not on the page
        """
        for level, asset in LEVEL_PAGE.items():
            if self.appear(asset):
                return level
        return 0

    def is_level_page(self):
        return self.appear(LEVEL_ENABLE) or self.appear(LEVEL_CURRENT)

    def map_level_get(self, plane, skip_first_screenshot=True):
        """
        Args:
            plane (MapPlane | int | str):

        Returns:
            int: Level of the map, 0 if not readable

        Pages:
            in: Any
            out: page_bigmap of the plane
        """
        if not self.bigmap_plane_set(plane):
            logger.warning(f'Map level: the big map does not show {plane}')
            return 0
        level = 0
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=3):
            level = self.map_level_button()
            if level:
                break
        logger.attr('MapLevel', f'{plane} {level_name(level)}')
        return level

    def map_level_set(self, plane, level, skip_first_screenshot=True):
        """
        Put a map at a level.

        Args:
            plane (MapPlane | int | str):
            level (int):

        Returns:
            bool: If the map is at the level

        Pages:
            in: Any
            out: page_bigmap of the plane
        """
        if level not in MAP_LEVEL_BUTTON:
            logger.warning(f'Map level {level_name(level)} is not known to APC, the map is left as it is')
            return False
        if self.map_level_get(plane, skip_first_screenshot=skip_first_screenshot) == level:
            return True
        logger.info(f'Map level set: {plane} -> {level_name(level)}')
        taps = 0
        for _ in self.loop(timeout=40):
            # End
            if self.appear(BIGMAP_GOTO_WORLD) and self.map_level_button() == level:
                logger.info(f'Map level is {level_name(level)}')
                return True
            if self.handle_level_guide():
                continue
            if self.is_level_page():
                selected = self.map_level_selected()
                if selected == level:
                    if taps >= LEVEL_TAPS and self.appear(LEVEL_ENABLE) \
                            and self.interval_is_reached(LEVEL_ENABLE, interval=3):
                        # One takes. 13 did nothing in the 40 s of 12-22, the task goes on without the level then
                        logger.info(f'The level is not taken after {taps} taps')
                        break
                    if self.appear_then_click(LEVEL_ENABLE, interval=3):
                        taps += 1
                        continue
                    if self.appear(LEVEL_CURRENT):
                        # The map is at it already: the big map was read before it showed the new level
                        self.click_interval(LEVEL_CLOSE, interval=3)
                    continue
                # A level without a template is a higher one (IV+), the arrow left comes down to the known ones
                arrow = LEVEL_NEXT if 0 < selected < level else LEVEL_PREV
                self.click_interval(arrow, interval=1.5)
                continue
            if self.appear(BIGMAP_GOTO_WORLD):
                self.click_interval(MAP_LEVEL_BUTTON[1], interval=3)
                continue
        logger.warning(f'Map level of {plane} not set to {level_name(level)}')
        return False

    def map_level_restore(self):
        """
        Put back the maps a run left at a level of its own (map_level_hold), e.g. after a crash.

        Returns:
            bool: If every map is back

        Pages:
            in: Any
            out: page_bigmap if a map was put back, else unchanged
        """
        record = MapLevelRecord(self.config)
        ok = True
        for plane, level in record.pending().items():
            if level not in MAP_LEVEL_BUTTON:
                # Asked again at every restart otherwise, and never done
                logger.warning(f'Map {plane} cannot be put at level {level_name(level)}: APC does not know the levels '
                               f'above {level_name(max(MAP_LEVEL_BUTTON))} yet, please choose it on the big map')
                record.clear(plane)
                continue
            logger.info(f'Map level: {plane} goes back to {level_name(level)}')
            if self.map_level_set(plane, level):
                record.clear(plane)
            else:
                ok = False
        return ok

    @contextmanager
    def map_level_hold(self, plane, level):
        """
        A map at a level for a while: the level it had is written down first, put back on leaving, also on an
        error (and by map_level_restore() after a crash: the restart calls it).

        Yields:
            bool: If the map is at the level
        """
        before = self.map_level_get(plane)
        if not before:
            logger.warning(f'Map level of {plane} not readable, the map is left as it is')
            yield False
            return
        if before == level:
            yield True
            return
        record = MapLevelRecord(self.config)
        record.set(plane, before)
        try:
            yield self.map_level_set(plane, level)
        finally:
            if self.map_level_set(plane, before):
                record.clear(plane)


def map_level_restore_pending(config, device):
    """
    After a restart: put back the maps a crashed run left at a level of its own. Nothing to do (no UI) if none.

    Args:
        config (Config):
        device (Device):
    """
    if not MapLevelRecord(config).pending():
        return
    MapLevel(config=config, device=device).map_level_restore()
