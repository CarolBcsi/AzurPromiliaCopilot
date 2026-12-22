"""
KiboRare: look for the 珍迹 kibo of the open world, 星云伊欧 on 新芽山谷 and 绒心布里尼 on 弗利斯城邦.

One a map stands at one of a few points of the game data (RARE_SPOTS), a new one on Mondays and Thursdays at the daily
reset. While there is one the big map shows a notice with its icon, without a place. The client learns its place, and
the big map and the minimap mark it, only within RARE_SPOTS' metres of it: so the points are visited one after the
other, those next to a teleport first, and the big map is looked at from each. What is done with a kibo that is found
is the player's setting SpecialKibo.Rare (tasks/kibo/special_catch.py rare_run).

A point that was looked at stays empty until the next refresh, the search goes on where the last run ended.
"""
import math
import time
from datetime import timedelta

from alasio.base.scheduler.task_entry import alasio_task
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.map.bigmap.asset import BIGMAP_RARE_CARD
from module.base.server_day import RESET_HOUR, server_now
from module.config.config_file import ConfigFile
from module.turns import TurnLimit, time_up, turn_delay
from tasks.kibo.hunt import usable_landings
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.special import RARE
from tasks.kibo.special_catch import SpecialKiboCatch
from tasks.map.keywords import MapMarkerType, MapPlane, Teleport

# The mark of world_filter_mark type 97 珍迹奇波
RARE_MARK = 97
# Metres to a point from where its kibo is surely in the client's range: it roams a little around the point
LOOK_METRES = 90.
# A mark this close to a point is its kibo
SPOT_METRES = 60.
# Runs that may fail to reach a point
POINT_TRIES = 2
# A notice that comes late: frames without it before it counts as missing
CARD_SECONDS = 2.5


def rare_refresh(days, now=None):
    """
    Args:
        days (tuple[int]): Weekdays of a new kibo, 1 is Monday
        now (float): Unix time

    Returns:
        float: Unix time of the last refresh
    """
    moment = server_now(now)
    day = moment.replace(hour=RESET_HOUR, minute=0, second=0, microsecond=0)
    if day > moment:
        day -= timedelta(days=1)
    while day.isoweekday() not in days:
        day -= timedelta(days=1)
    return day.timestamp()


def rare_order(points, landings):
    """
    Args:
        points (tuple): ((x, height, z), ...)
        landings (iterable[Teleport]): Usable ones of the map

    Returns:
        list[tuple[int, float]]: (index, metres to go from the nearest landing until the point is in range), the
            shortest first; points without a landing are left out
    """
    landings = list(landings)
    if not landings:
        return []
    out = []
    for index, (x, _, z) in enumerate(points):
        metres = min(math.dist((x, z), t.landing[:2]) for t in landings)
        out.append((index, max(metres - LOOK_METRES, 0.)))
    return sorted(out, key=lambda row: (row[1], row[0]))


class RareRecord:
    """
    config/<config>.kibo_rare.json: {plane: {'refresh', 'state', 'visited', 'failed', 'position'}}, of the current
    refresh.

    state: 'seen' (the notice, not looked for or not found yet), 'found', 'none' (every point looked at), 'done'
    """

    def __init__(self, file, readonly=False):
        self.file = file
        self.readonly = readonly
        data = file.load() if not readonly and file.exists() else {}
        self.planes = {int(k): v for k, v in (data.get('planes') or {}).items()}

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_rare'), readonly=bool(getattr(config, 'is_template_config', False)))

    def row(self, plane, now=None):
        """
        Returns:
            dict: The row of the current refresh, an empty one if the saved one is older
        """
        refresh = int(rare_refresh(RARE_SPOTS[plane][1], now))
        row = self.planes.get(plane)
        if row is None or row.get('refresh') != refresh:
            row = {'refresh': refresh, 'state': '', 'visited': [], 'failed': [], 'position': None}
            self.planes[plane] = row
        return row

    def save(self):
        if not self.readonly:
            self.file.save({'planes': {str(k): v for k, v in sorted(self.planes.items())}})


class KiboRare(SpecialKiboCatch):
    @cached_property
    def rare_record(self):
        return RareRecord.for_config(self.config)

    def rare_card(self, plane):
        """
        Returns:
            bool | None: If the big map of `plane` tells of a 珍迹 kibo, None if the map does not open

        Pages:
            in: Any
            out: page_bigmap
        """
        if not self.bigmap_plane_set(MapPlane.find(plane)):
            return None
        for _ in self.loop(timeout=CARD_SECONDS, skip_first=False):
            if self.appear(BIGMAP_RARE_CARD):
                return True
        return False

    def rare_mark(self, plane, position):
        """
        Look on the big map around a point for the mark of the kibo.

        Args:
            plane (int):
            position (tuple[float, float]): World (x, z)

        Returns:
            tuple[float, float] | None: Where it stands

        Pages:
            in: Any
            out: page_bigmap
        """
        if not self.bigmap_plane_set(MapPlane.find(plane)):
            return None
        # Zoomed out to 15 % the mark is not drawn
        if self.bigmap_goto(position, allow_zoom_out=False) is None:
            return None
        marks = [m.position for m in self.bigmap_markers(kinds=[MapMarkerType.find(RARE_MARK)])
                 if m.kind is not None and m.position is not None and math.dist(m.position, position) <= SPOT_METRES]
        return min(marks, key=lambda at: math.dist(at, position), default=None)

    def rare_landings(self, plane):
        """
        Returns:
            list[Teleport]: Landings of a map that can be used
        """
        return usable_landings(Teleport.instances.values(), self.collect_locked(), (plane,)).get(plane, [])

    def rare_search(self, plane, limit):
        """
        Visit the points of a map until the mark shows.

        Args:
            plane (int):
            limit (Timer): No new point after it

        Returns:
            tuple[float, float] | None: Where the kibo stands. None with state 'none' if it is at no point,
                with state 'seen' if points are left

        Pages:
            in: Any
            out: Any
        """
        record = self.rare_record
        row = record.row(plane)
        points = RARE_SPOTS[plane][3]
        order = rare_order(points, self.rare_landings(plane))
        for index, metres in order:
            if index in row['visited'] or row['failed'].count(index) >= POINT_TRIES:
                continue
            if time_up(limit):
                logger.info(f'[KiboRare] time is up, {len(row["visited"])} of {len(points)} points looked at')
                return None
            x, height, z = points[index]
            logger.hr(f'Rare kibo point {index + 1} / {len(points)}', level=2)
            logger.info(f'({x:.0f}, {z:.0f}), {metres:.0f} m from a landing until it is in range')
            if not self.world_goto(plane, (x, z), threshold=LOOK_METRES, height=height):
                logger.warning(f'[KiboRare] point {index + 1} not reached')
                row['failed'].append(index)
                record.save()
                continue
            at = self.rare_mark(plane, (x, z))
            row['visited'].append(index)
            if at is not None:
                logger.warning(f'[KiboRare] found at ({at[0]:.0f}, {at[1]:.0f})')
                row.update(state='found', position=[round(v, 1) for v in at])
                record.save()
                return at
            record.save()
        if all(index in row['visited'] or row['failed'].count(index) >= POINT_TRIES for index, _ in order):
            row['state'] = 'none'
            record.save()
        return None

    def rare_visit(self, plane, limit):
        """
        One map: the notice, the search if the player wants it, the kibo.

        Args:
            plane (int):
            limit (Timer):

        Returns:
            bool: If points are left for the next run

        Pages:
            in: Any
            out: Any
        """
        record = self.rare_record
        row = record.row(plane)
        if row['state'] in ('none', 'done'):
            return False
        cn = MapPlane.find(plane).cn
        self.special_name = KiboSpecies.instances[RARE_SPOTS[plane][0]].cn
        card = self.rare_card(plane)
        logger.attr('KiboRare', f'{cn}: {"unknown" if card is None else "here" if card else "none"}')
        if not card:
            return False
        search = self.config.KiboRare.Search == 'search'
        if search and self.rare_week_done():
            logger.info(f'[KiboRare] {self.special_name}: this week\'s star-links are used up')
            search = False
        if not row['state']:
            row['state'] = 'seen'
            record.save()
            self.special_report('seen', RARE, f'它在{cn}出现了，' + ('正在找它' if search else '没有去找它'))
        if not search:
            return False
        at = self.rare_search(plane, limit)
        if at is None:
            if row['state'] == 'none':
                seen, points = len(row['visited']), len(RARE_SPOTS[plane][3])
                self.special_report('left', RARE, f'{cn}的 {points} 个出没地点看过 {seen} 个，没有找到它')
                return False
            return True
        # Within its range already, the last metres are walked with the way around walls
        self.world_goto(plane, at, threshold=15.)
        result = self.rare_run(at)
        logger.attr('KiboRare', result)
        row['state'] = 'done'
        record.save()
        return False

    @alasio_task('KiboRare')
    def run(self):
        """
        Pages:
            in: Any
            out: page_main
        """
        config = self.config.KiboRare
        limit = TurnLimit(self.config, config.TimeLimit * 60).start()
        started = time.time()
        more = False
        self.ui_goto_main()
        for plane in RARE_SPOTS:
            if more and time_up(limit):
                break
            more |= self.rare_visit(plane, limit)
        self.ui_goto_main()
        logger.info(f'[KiboRare] {time.time() - started:.0f} s')
        if more:
            turn_delay(self.config, more=True)
        else:
            self.config.task_delay(server_update=True)
