"""
What APC did about the 珍迹 kibo of each map since its last refresh, for KiboRare and for the walks of all tasks.
"""
from datetime import timedelta

from module.base.server_day import RESET_HOUR, server_day, server_now, server_week
from module.config.config_file import ConfigFile
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.lost_cards import LostCards

# Tries at a kibo that was found, over the runs of a refresh
CATCH_TRIES = 3
# So many more of a refresh without a hit and without a card used up do not count as one
EMPTY_TRIES = 2
# Star-links of each 珍迹 species a week
RARE_WEEK = 2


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


def rare_week_caught(config, plane):
    """
    Returns:
        int: Star-links of the 珍迹 species of a map this week, by the record of what APC caught
    """
    from tasks.kibo.keywords import KiboSpecies
    from tasks.kibo.shiny import ShinyRecord
    if plane not in RARE_SPOTS:
        return 0
    week = server_week()
    species = KiboSpecies.instances[RARE_SPOTS[plane][0]]
    # Rows of before 12-22 have the name only
    return sum(row['status'] == 'caught' and server_week(row['time']) == week
               and (row.get('species') == species.id or row['name'].endswith((species.cn, species.jp)))
               for row in ShinyRecord.for_config(config).rows)


def rare_open(config):
    """
    No look at the game.

    Returns:
        list[int]: Maps with a 珍迹 kibo that KiboRare may still catch today, if the player wants that: its run of today
            is not over yet, and the last look at the map showed the notice, or there was none since the refresh, or
            it is searched for without one
    """
    if getattr(getattr(config, 'SpecialKibo', None), 'Rare', 'notify') != 'weaken' \
            or config.cross_get('KiboRare', 'KiboRare', 'Search', default='notify') != 'search' \
            or config.cross_get('KiboRare', 'Scheduler', 'Enable', default=False) is not True:
        return []
    next_run = config.cross_get('KiboRare', 'Scheduler', 'NextRun')
    if next_run is None or next_run >= config.servertime.get_next_update(f'{RESET_HOUR:02}:00') \
            or LostCards.for_config(config).is_over(special=True):
        return []
    record = RareRecord.for_config(config)
    return [plane for plane in RARE_SPOTS
            if not record.is_over(plane) and record.row(plane)['state'] != 'none'
            and not record.row(plane).get('empty') and rare_week_caught(config, plane) < RARE_WEEK]


class RareRecord:
    """
    config/<config>.kibo_rare.json: {plane: {'refresh', 'state', 'visited', 'failed', 'given_up', 'position',
    'tries', 'empties', 'empty', 'notice', 'told'}}, of the current refresh.

    state: 'seen' (the notice, not looked for or not found yet), 'found', 'none' (every point looked at), 'done'
    empty: If the last look at the map showed no notice, and none before it, and nobody goes there without one
    notice: If the big map told of it since the refresh. False if it is searched for without
    told: If the player was told of it on a walk, with SpecialKibo.Rare = notify
    tries: Of catching it, by any task, counted before each one: a try that ends in an error is one too
    empties: Tries without a hit and without a card used up that were taken off again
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
            row = {'refresh': refresh, 'state': '', 'visited': [], 'failed': [], 'position': None, 'tries': 0}
            self.planes[plane] = row
        return row

    def given_up(self, plane, now=None):
        """
        Returns:
            list[int]: Points a walk was given up to today, once for each, to be added to
        """
        row, day = self.row(plane, now), server_day(now)
        if row.get('given_up', {}).get('day') != day:
            row['given_up'] = {'day': day, 'points': []}
        return row['given_up']['points']

    def is_over(self, plane, now=None):
        """
        Returns:
            bool: If nothing is to be done with the kibo of a map until the next refresh
        """
        if plane not in RARE_SPOTS:
            return False
        row = self.row(plane, now)
        return row['state'] == 'done' or row.get('tries', 0) >= CATCH_TRIES

    def save(self):
        if not self.readonly:
            self.file.save({'planes': {str(k): v for k, v in sorted(self.planes.items())}})
