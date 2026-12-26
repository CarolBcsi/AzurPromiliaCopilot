"""
Hours the stations of the homestead stood still, a game day and station: config/<config>.home_loop.json, read by the
daily report.

    {"days": {"2026-12-23": {"stations": {"2020": {"name": "熔炼铺", "stopped_h": 3.5, "causes": {"material": 3.5},
                                          "lacks": {"common_item:303007": 3.5}}},
                             "table_empty_h": 0.0, "eaten": [9.5, 8100, 7900],
                             "income": 326000, "planned": 1430000, "hours": 24.0,
                             "run": {"hours": 24.0, "begun": {"304003": 500}, "handed": {"common_item:1200008": 38}}}},
     "now": {"2020": {"name": "熔炼铺", "until": 1797984000, "stops_by": "common_item:303007"}}}

The key of a day is the game day, from 04:00 to 04:00. `income` is what the
orders and sales of the home paid, not the balance. `planned` is what the day plan
would have brought in the `hours` of the day that were counted. `eaten` is what the
table lost in how many hours, and what the food forecast says of them: the hours
between two reads without food put on it. `eaten_worst` is the visit the forecast
missed by most. `run` is what the loop itself did in the hours it led: the pieces it
started and the goods its orders took, to measure what the homestead really makes.
"""
from collections import Counter
from datetime import timedelta

from module.base.server_day import RESET_HOUR, server_date, server_now
from module.config.config_file import ConfigFile

DAYS_KEPT = 30
# Production is measured over a week: what is made changes with the plan of the day
MEASURED_DAYS = 7
# Hours of table reads that tell how much the kibo eat, and the least and most of it
EATEN_LEAST = 12
EATS = (0.8, 1.5)
# A longer gap between two visits is none of the hours the loop led: with the mode off nothing is written here
LED_GAP = 24 * 3600


def game_days(start, end):
    """
    Args:
        start (float): Unix seconds
        end (float):

    Returns:
        list[tuple[str, float]]: (game day, hours of it between the two)
    """
    out = []
    at = server_now(float(start))
    stop = server_now(float(end))
    while at < stop:
        day = server_date(at)
        turn = at.replace(year=day.year, month=day.month, day=day.day, hour=RESET_HOUR, minute=0, second=0,
                          microsecond=0) + timedelta(days=1)
        upto = min(stop, turn)
        out.append((day.isoformat(), (upto - at).total_seconds() / 3600))
        at = upto
    return out


class HomeDaily:
    def __init__(self, config, folder=None):
        self.file = ConfigFile(config, 'home_loop', folder=folder)
        self.readonly = folder is None and bool(getattr(config, 'is_template_config', False))
        data = self.file.load() if not self.readonly and self.file.exists() else {}
        self.days = data.get('days') or {}
        self.now = data.get('now') or {}
        # When the hours were counted last
        self.time = int(data.get('time') or 0)
        # On the table then, None if unknown
        self.satiety = data.get('satiety')
        # If the loop led then
        self.ran = bool(data.get('ran'))

    def day(self, name):
        return self.days.setdefault(name, {'stations': {}, 'table_empty_h': 0., 'income': 0, 'planned': 0, 'hours': 0.})

    def count(self, now, before, table_empty=False, income=0, planned=0, eaten=(0., 0, 0), ran=False, begun=(),
              handed=None):
        """
        Add the hours since the last count.

        Args:
            now (int): Unix seconds
            before (dict[int, tuple]): HomeBuilding id -> (name, unix seconds its queue was empty, cause, key of what
                lacked), as the last visit left it
            table_empty (bool): If the table was read at 0 when the last visit left and when this one came. Between
                a read above 0 and one of 0 the moment is not known (the drain went from 150 to 3255 an hour), so
                the hours are the least they can be
            income (int): Home coins of the orders and sales of this visit
            planned (float): Coins a day of the day plan
            eaten (tuple[float, int, float]): Hours, satiety gone from the table, satiety expected
            ran (bool): If the loop leads
            begun (Iterable[tuple[str, int]]): (recipe key, pieces) started on this visit
            handed (dict[str, int] | None): Item key -> pieces the orders of this visit took
        """
        if self.time and self.time < now:
            for day, hours in game_days(self.time, now):
                entry = self.day(day)
                entry['hours'] = round(entry.get('hours', 0.) + hours, 3)
                entry['planned'] = round(entry.get('planned', 0) + planned * hours / 24)
                if ran and self.led(now):
                    run = self.run(day)
                    run['hours'] = round(run['hours'] + hours, 3)
            for building, (name, until, cause, *lacks) in before.items():
                for day, hours in game_days(max(until, self.time), now):
                    entry = self.day(day)['stations'].setdefault(
                        str(building), {'name': name, 'stopped_h': 0., 'causes': {}})
                    entry['stopped_h'] = round(entry['stopped_h'] + hours, 3)
                    entry['causes'][cause] = round(entry['causes'].get(cause, 0.) + hours, 3)
                    if lacks and lacks[0]:
                        known = entry.setdefault('lacks', {})
                        known[lacks[0]] = round(known.get(lacks[0], 0.) + hours, 3)
            if table_empty:
                for day, hours in game_days(self.time, now):
                    entry = self.day(day)
                    entry['table_empty_h'] = round(entry['table_empty_h'] + hours, 3)
        if ran:
            run = self.run(game_days(now, now + 1)[0][0])
            for name, amounts in (('begun', begun), ('handed', (handed or {}).items())):
                for key, amount in amounts:
                    run[name][key] = run[name].get(key, 0) + amount
        self.ran = ran
        if income > 0:
            self.day(game_days(now, now + 1)[0][0])['income'] += income
        if eaten[0]:
            entry = self.day(game_days(now, now + 1)[0][0])
            entry['eaten'] = [round(a + b, 2) for a, b in zip(entry.get('eaten') or (0., 0, 0), eaten)]
            # the sum of a day may be right with every part of it wrong
            _, gone, expected = entry.get('eaten_worst') or (0., 0, 0)
            if abs(eaten[1] - eaten[2]) > abs(gone - expected):
                entry['eaten_worst'] = [round(n, 2) for n in eaten]
        self.time = int(now)

    def led(self, now):
        """If the loop led since the last count"""
        return self.ran and self.time > 0 and 0 <= now - self.time <= LED_GAP

    def run(self, name):
        return self.day(name).setdefault('run', {'hours': 0., 'begun': {}, 'handed': {}})

    def measured(self, now, begun=(), handed=None):
        """
        Args:
            now (int): Unix seconds
            begun (Iterable[tuple[str, int]]): Of this visit, which is not counted yet
            handed (dict[str, int] | None): Likewise

        Returns:
            tuple[Counter, Counter, float]: Recipe key -> pieces started, item key -> pieces the orders took, and the
                days it took: the last week of days the loop led, of the ones kept. After days away the homestead makes
                what it made before
        """
        led = sorted(name for name, entry in self.days.items() if 'run' in entry)[-MEASURED_DAYS:]
        started, taken = Counter(), Counter(handed or {})
        for key, amount in begun:
            started[key] += amount
        hours = (now - self.time) / 3600 if self.led(now) else 0.
        for run in (self.days[name]['run'] for name in led):
            started.update(run['begun'])
            taken.update(run['handed'])
            hours += run['hours']
        return started, taken, hours / 24

    def eats(self, now):
        """
        Args:
            now (int): Unix seconds

        Returns:
            float: Satiety the table lost in the last week for one that was expected, 1. if watched for too short. It
                was 1.15 on 12-25: a plan that takes less eats a full table in a week
        """
        since = game_days(now - MEASURED_DAYS * 86400, now)[0][0]
        rows = [entry['eaten'] for name, entry in self.days.items() if name > since and entry.get('eaten')]
        hours, gone, expected = (sum(column) for column in zip(*rows)) if rows else (0., 0, 0)
        if hours < EATEN_LEAST or expected <= 0:
            return 1.
        return min(max(gone / expected, EATS[0]), EATS[1])

    def save(self, plan):
        """
        Args:
            plan (LoopPlan): Of this visit
        """
        self.now = {str(o.building): {'name': o.name, 'until': o.until, 'stops_by': o.stops_by, 'cause': o.cause}
                    for o in plan.outlooks if o.until is not None}
        self.days = {k: self.days[k] for k in sorted(self.days)[-DAYS_KEPT:]}
        if self.readonly:
            return
        self.file.save({'days': self.days, 'now': self.now, 'time': self.time,
                        'satiety': self.satiety, 'ran': self.ran})
