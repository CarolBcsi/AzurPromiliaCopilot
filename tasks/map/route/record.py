"""
Bookkeeping of route targets: when each was taken or failed, so a rerun skips what has not respawned.

The record is a small JSON file under config/, one per Alasio config (config/<config name>.route.json), next
to the config database; entries whose target is back are dropped when the record is saved.

    record = RouteRecord.for_config(self.config.config_name)
    targets = record.filter(select_targets(100000, items=[copper]))
    ...
    record.done(target)        # or record.failed(target)
    record.save()

Respawn rules are the spawnerReborn of the game (tasks/map/route/target.py RouteTarget.reborn):
'2' daily at 04:00 server time (UTC+8), '5|1|4' at the daily reset after it was taken, '1|<s>' <s> seconds after
it was taken, '6|<s>' monsters <s> seconds after the fight. Without a rule an object does not come back (chests,
puzzles, 星律), except wild kibo, which the game refreshes at 04:00 (pet.petDailyRefreshProb).
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

from alasio.ext import env

SERVER_TZ = timezone(timedelta(hours=8))
DAILY_RESET_HOUR = 4
# A failed target is tried again after this many seconds; after MAX_FAILS failures in a row it waits until it
# would have respawned
FAILED_RETRY = 1800
MAX_FAILS = 3
NEVER = float('inf')
# Categories that come back at the daily reset although their spawner has no rule
DAILY_WITHOUT_RULE = ('kibo',)


def next_daily_reset(after):
    """
    Args:
        after (float): Unix time

    Returns:
        float: Unix time of the first daily reset (04:00 UTC+8) after `after`
    """
    moment = datetime.fromtimestamp(after, SERVER_TZ)
    reset = moment.replace(hour=DAILY_RESET_HOUR, minute=0, second=0, microsecond=0)
    if reset <= moment:
        reset += timedelta(days=1)
    return reset.timestamp()


def respawn_time(rule, taken, kind=''):
    """
    Args:
        rule (str): spawnerReborn, e.g. '2', '1|86400', '6|600', ''
        taken (float): Unix time the target was taken
        kind (str): Category of the target

    Returns:
        float: Unix time the target is back, NEVER if it does not come back
    """
    parts = [p for p in str(rule or '').split('|') if p]
    if not parts:
        return next_daily_reset(taken) if kind in DAILY_WITHOUT_RULE else NEVER
    if parts[0] in ('2', '5'):
        return next_daily_reset(taken)
    if parts[0] in ('1', '6') and len(parts) > 1 and parts[1].isdigit():
        return taken + int(parts[1])
    # Unknown rule: assume the daily reset rather than never visiting the target again
    return next_daily_reset(taken)


class RouteRecord:
    def __init__(self, file):
        self.file = file
        # target key -> {'status': 'done' | 'failed', 'time': unix time, 'until': unix time or None, 'fails': n}
        self.entries = {}
        if os.path.exists(file):
            with open(file, encoding='utf-8') as f:
                data = json.load(f)
            self.entries = data.get('targets', {})

    @classmethod
    def for_config(cls, config_name):
        return cls(os.path.join(str(env.PROJECT_ROOT), 'config', f'{config_name}.route.json'))

    def __len__(self):
        return len(self.entries)

    def done(self, target, now=None):
        """The target was taken: gathered, opened, defeated"""
        now = time.time() if now is None else now
        until = respawn_time(target.reborn, now, target.kind)
        self.entries[target.key] = {'status': 'done', 'time': int(now), 'until': None if until == NEVER else int(until),
                                    'fails': 0}

    def failed(self, target, now=None):
        """The target could not be reached or was not there"""
        now = time.time() if now is None else now
        fails = self.entries.get(target.key, {}).get('fails', 0) + 1
        if fails >= MAX_FAILS:
            until = respawn_time(target.reborn, now, target.kind)
            until = now + FAILED_RETRY if until == NEVER else until
        else:
            until = now + FAILED_RETRY
        self.entries[target.key] = {'status': 'failed', 'time': int(now), 'until': int(until), 'fails': fails}

    def available(self, target, now=None):
        """
        Returns:
            bool: True if the target is not in the record or has respawned
        """
        entry = self.entries.get(target.key)
        if entry is None:
            return True
        until = entry.get('until')
        if until is None:
            return False
        return (time.time() if now is None else now) >= until

    def filter(self, targets, now=None):
        """Targets that are available now"""
        now = time.time() if now is None else now
        return [t for t in targets if self.available(t, now)]

    def prune(self, now=None):
        """Drop the entries of targets that are back, a failed one keeps its count until it is taken"""
        now = time.time() if now is None else now
        for key in list(self.entries):
            entry = self.entries[key]
            if entry['status'] == 'done' and entry.get('until') is not None and now >= entry['until']:
                del self.entries[key]

    def save(self, now=None):
        self.prune(now)
        os.makedirs(os.path.dirname(self.file) or '.', exist_ok=True)
        temp = self.file + '.tmp'
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'targets': dict(sorted(self.entries.items()))}, f, separators=(',', ':'))
        os.replace(temp, self.file)
