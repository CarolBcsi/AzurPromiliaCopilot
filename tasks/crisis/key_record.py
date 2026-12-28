"""
What a fight of 危机讨伐 that did not come to its end has spent.

The key (晶钥石) is taken at the chest, or without a chest when the stage goes straight to MVP (12-28), and a restart, a
stuck game or the player's stop can come between that and the count of today. So the balance is written down before the
fight, and the next run compares it: config/<config>.crisis_settlement.json

    {"day": the game day, "stage": "CrisisStage_10608", "cost": 1, "keys": 11, "runs": CrisisRunsToday then,
     "activity": the weekly activity then, "paused": the balance that cannot be explained}
    {"day", "closed": true} after a fight whose end was seen
    "notes" beside either of them, for the daily report: {"day", "price": {"stage", "shown", "cost"},
     "unpaid": {"stage", "keys"}}

- as many keys as before: nothing was spent, the runs of today go on (12-28 04:49 on a live account: a lesson card
  stopped the fight, the second try won)
- fewer by whole runs: those runs count for today
- anything else: no more regular fights in this visit, the log and the daily report say so

Where keys come from, by the game's data: 5 every Monday at 04:00 while there are not more than 10 (currency 411), and
one from each of the five chests of the weekly activity (activity_reward), over the 10 as well: 11 on 12-28. The day
ends the record, so Monday is never in between; a chest can be, DailyQuest runs before the second try.
"""
import re

from alasio.logger import logger

from module.base.server_day import server_day
from module.config.config_file import ConfigFile

# Points of the weekly activity whose chest has a key
KEY_CHESTS = (20, 40, 60, 80, 100)


def is_count(value):
    return type(value) is int and value >= 0


class KeyRecord:
    def __init__(self, config, folder=None):
        """
        Args:
            config (Config):
            folder (str): Where the configs are
        """
        self.config = config
        self.file = ConfigFile(config, 'crisis_settlement', folder=folder)

    def weekly_activity(self):
        self.config.WeeklyActivity.update()
        return self.config.WeeklyActivity.Value

    def save(self, row):
        """
        Args:
            row (dict): The record, the notes of the file stay
        """
        notes = self.file.load().get('notes') if self.file.exists() else None
        self.file.save({**row, 'notes': notes} if notes else row)

    def note(self, key, **data):
        """
        Something the player should know, module/report.py tells it

        Args:
            key (str): price for a stage that was not entered as its card shows another price, unpaid for one won
                without a chest and with as many keys as before
        """
        # Without a record none is open
        row = self.file.load() if self.file.exists() else {'day': server_day(), 'closed': True}
        notes = row.get('notes') or {}
        if notes.get('day') != server_day():
            notes = {'day': server_day()}
        self.file.save({**row, 'notes': {**notes, key: data}})

    def open(self, keys, cost, stage):
        """
        Before a fight

        Args:
            keys (int): Balance, read twice
            cost (int): Of one run
            stage (str):
        """
        self.save({'day': server_day(), 'stage': stage, 'cost': cost, 'keys': keys,
                   'runs': self.config.CrisisRunsToday.Value, 'activity': self.weekly_activity()})

    def close(self):
        """What the fights spent is counted"""
        self.save({'day': server_day(), 'closed': True})

    def pending(self):
        """
        Call it before anything reads the keys anew, see `keys` below.

        Returns:
            dict | None: The record of a fight of today whose end was not seen. If the file cannot be read, or is of an
                older format: only `keys`, the balance the dashboard had last today, None without one
        """
        if not self.file.exists():
            return None
        row = self.file.load()
        day = row.get('day')
        if isinstance(day, str) and re.fullmatch(r'\d{4}-\d\d-\d\d', day):
            if day < server_day() or row.get('closed') is True:
                return None
            if day == server_day() and all(is_count(row.get(key)) for key in ('keys', 'cost', 'runs', 'activity')) \
                    and row['cost']:
                return row
        key = self.config.CrisisKey
        return {'keys': key.Value if server_day(key.Time) == server_day() else None}

    def settle(self, row, keys, cost=1):
        """
        Args:
            row (dict): From pending()
            keys (int): Balance now, read twice
            cost (int): Of one run, for a record that does not know it

        Returns:
            bool: If the regular fights of today can go on, the runs the record was open for are counted then
        """
        known = 'runs' in row
        before = row['keys']
        cost = row.get('cost', cost)
        if known:
            now = self.weekly_activity()
            before += sum(row['activity'] < points <= now for points in KEY_CHESTS)
        runs, rest = divmod(before - keys, cost) if before is not None else (0, 0)
        if runs < 0 or rest:
            if known:
                logger.warning(f'危机讨伐：上次战斗中断，晶钥石 {before} 变成 {keys}，对不上，这次先不打常规关卡 / '
                               f'The last crisis fight was cut off and its keys do not add up ({before}, now {keys}), '
                               f'no regular stage this time')
                self.save({**row, 'paused': keys})
                return False
            # Nothing says that a fight was open at all
            runs = 0
        if not known:
            logger.info(f'The record of the last crisis fight is not readable, by the keys ({before}, now {keys}) '
                        f'{runs} runs were done since')
        total = row.get('runs', self.config.CrisisRunsToday.Value) + runs
        if total > self.config.CrisisRunsToday.Value:
            self.config.CrisisRunsToday.set(total)
        logger.info(f'The last crisis fight was cut off, {runs} runs paid: keys {before}, now {keys}. '
                    f'{self.config.CrisisRunsToday.Value} runs today')
        self.close()
        return True
