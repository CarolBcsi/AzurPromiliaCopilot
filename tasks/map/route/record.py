"""
Bookkeeping of route targets: when each was taken or failed, so a rerun skips what has not respawned.

The record is a small JSON file under config/, one per Alasio config (config/<config name>.route.json), next
to the config database.

It also learns which targets cannot be reached: one that fails on UNREACHABLE_DAYS different days (server days,
04:00 to 04:00) without being taken in between is unreachable for UNREACHABLE_SECONDS, or until the game data of
its plane changes (a node in a rock niche, a chest behind a wall); plans leave it out. Wild kibo are placed anew
every day, a spot reached without one is empty today: for them only the walks that did not get there count. A
target taken before counts more (weight()), so a time-limited run starts with the nodes known to work.

An exploration challenge lost SOLVER_TRIES times by its solver waits for another version of the solver, or a higher
星识等级 where it is a fight (tasks/explore/solver_versions.py): waits_for_solver(). One won with 1 or 2 stars waits for
that at once, while the panel counts it already: won(), counted(). One without stars is done, but not confirmed until
the tick on its tent was seen (confirm()): where the panel misses more than the record has open, those get a look
(look_due()).

    record = RouteRecord.for_config(self.config)
    targets = record.filter(select_targets(100000, items=[copper]))
    ...
    record.done(target)        # or record.failed(target)
    record.save()

Respawn rules are the spawnerReborn of the game (tasks/map/route/target.py RouteTarget.reborn):
'2' daily at 04:00 server time (UTC+8), '5|1|4' at the daily reset after it was taken, '1|<s>' <s> seconds after
it was taken, '6|<s>' monsters <s> seconds after the fight. Without a rule an object does not come back (chests,
puzzles, 星律), except wild kibo, which the game refreshes at 04:00 (pet.petDailyRefreshProb).
"""
import time
from datetime import datetime, timedelta

from alasio.logger import logger

from module.base.server_day import RESET_HOUR, SERVER_TZ
from module.config.config_file import ConfigFile
from module.unreachable import KINDS, REASONS, UnreachableStore, target_name
from tasks.explore.solver_versions import FIGHT_TYPES, solver_version

# Server cycle of the 1501/1502 wild nests. 12/17 before 04:00 was the 12/16 game day. Seen on CN only, JP is assumed
# to have the same phase: if not, its nests are visited up to two days after their refill.
WILD_EGG_CYCLE = 'wild_egg_cycle'
WILD_EGG_RESET = datetime(2026, 12, 16, RESET_HOUR, tzinfo=SERVER_TZ).timestamp()
WILD_EGG_CYCLE_SECONDS = 3 * 86400
# Days of a daily chest spot that are kept
SPOT_DAYS = 30
# A failed target is tried again after this many seconds; after MAX_FAILS failures in a row it waits until it
# would have respawned
FAILED_RETRY = 1800
# After MAX_FAILS in a row, for a target that does not respawn: the next day brings another look
FAILED_RETRY_LONG = 86400
# A skipped target (e.g. map puzzle needing a different element Kibo) rests this long before retry so
# marathon runs do not loop on it endlessly, without counting toward unreachable days
SKIPPED_RETRY = 3600
MAX_FAILS = 3
# Tries of one solver version at a challenge before the spot waits for another one
SOLVER_TRIES = 3
# Tents a day to look at because the panel misses a challenge, and looks without a tick until one is open again
LOOKS_A_DAY = 3
LOOKS_WITHOUT_TICK = 2
# Looks that could not read the tent before it is not looked at any more
LOOKS_UNREAD = 3
# What is kept of a race whose finish chests still stand: three stars, a time too close to tell, fewer stars. 0.3.71 to
# 0.3.90 wrote 'checked' for a finish without chests, that is nothing to claim
RACE_FINISHES = ('gold', 'close', 'cleared')
# What a challenge keeps when it is won again
KEPT = 'stars', 'counted', 'finish', 'chests', 'panel'
# Visits only for the chests of a won challenge before nobody comes for them any more
CHEST_VISITS = 6
# A challenge with neither its enemies nor its chest there on this many server days rests for NOBODY_SECONDS, also at a
# higher level: 10309 had been finished by hand. A new version of its solver looks once more
NOBODY_DAYS = 3
NOBODY_SECONDS = 7 * 86400
# Visits to a challenge that wild kibo ended before its round, on one server day: what lives there is met again
ATTACKED_VISITS = 2
# Failed on this many server days without being taken in between: unreachable for UNREACHABLE_SECONDS
UNREACHABLE_DAYS = 2
UNREACHABLE_SECONDS = 14 * 86400
NEVER = float('inf')
# Categories that come back at the daily reset although their spawner has no rule, placed anew at random (wild kibo,
# pet.petDailyRefreshProb): one reached and not there is gone for today, that day does not make it unreachable
DAILY_WITHOUT_RULE = ('kibo',)
# Nodes with a 采集 row
GATHER_KINDS = ('flower', 'crop', 'herb', 'fruit', 'ore', 'tree', 'fibre', 'stone')
# A node with nothing there on this many days since it was last taken rests for EMPTY_SECONDS
EMPTY_DAYS = 3
EMPTY_SECONDS = 3 * 86400
# Targets that say nothing about the place once she is there: a fight lost or left, a kibo that is not there today, a
# special one left in peace, a round of a challenge
MET_THERE = ('kibo', 'boss', 'enemy_fixed', 'enemy_random', 'minigame')


def next_daily_reset(after):
    """
    Args:
        after (float): Unix time

    Returns:
        float: Unix time of the first daily reset (04:00 UTC+8) after `after`
    """
    moment = datetime.fromtimestamp(after, SERVER_TZ)
    reset = moment.replace(hour=RESET_HOUR, minute=0, second=0, microsecond=0)
    if reset <= moment:
        reset += timedelta(days=1)
    return reset.timestamp()


def server_day(moment):
    """
    Returns:
        int: Day number of the server, from one daily reset (04:00 UTC+8) to the next
    """
    return int((moment + (8 - RESET_HOUR) * 3600) // 86400)


def plane_data(plane):
    """Data version of the objects of a plane, '' if unknown"""
    from tasks.map.route.objects import load_objects
    try:
        return load_objects(plane).data
    except FileNotFoundError:
        return ''


def respawn_time(rule, taken, kind=''):
    """
    Args:
        rule (str): spawnerReborn, e.g. '2', '1|86400', '6|600', ''
        taken (float): Unix time the target was taken
        kind (str): Category of the target

    Returns:
        float: Unix time the target is back, NEVER if it does not come back
    """
    if kind == 'kibo_egg' and rule == WILD_EGG_CYCLE:
        cycle = (taken - WILD_EGG_RESET) // WILD_EGG_CYCLE_SECONDS + 1
        return WILD_EGG_RESET + cycle * WILD_EGG_CYCLE_SECONDS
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
    # UnreachableStore, the places the player has left out after some failures (WorldExplore.UnreachableSkip), None
    # while that is off
    skip = None

    def __init__(self, file):
        """
        Args:
            file (ConfigFile): config/<config name>.route.json
        """
        self.file = file
        # target key -> {'status': 'done' | 'failed' | 'unreachable', 'time': unix time, 'until': unix time or None,
        # 'stars': most stars of a scored challenge, 'counted': day the tent of one without stars had its tick,
        # 'look': server day its tent is looked at, 'looked': day of the last look, 'unticked': looks without a tick,
        # 'unread': looks that could not tell,
        # 'fails': failures in a row, 'taken': times taken, 'days': server days it failed on since it was last taken,
        # 'data': objects.json data version an unreachable one was marked with,
        # 'empty': server days a node had nothing there since it was last taken,
        # 'seen': days a daily chest spot was looked at, 1 filled or 0 empty,
        # 'nobody': server days a challenge had nobody and no chest there since anything of it was last seen,
        # 'attacked': [server day, visits] on which wild kibo attacked before the round of a challenge,
        # 'chests': of a challenge with stars, see chests_left() and look_at_chests(),
        # 'panel': day the 探索度 panel counted every challenge of its region, see panel_counts(),
        # 'tries', 'solver', 'level': tries of a challenge its solver lost, with which version and 星识等级}
        self.entries = file.load().get('targets', {})
        # 星识等级 of the account, 0 if not known
        self.player_level = 0
        # Key of the target visited now if that is only for its chests, see fetching()
        self.fetched = None

    @classmethod
    def for_config(cls, config):
        """
        Args:
            config (Config | str): The config or its name. By a name no place is left out, see `skip`
        """
        record = cls(ConfigFile(config, 'route'))
        record.skip = UnreachableStore.for_config(config)
        return record

    def __len__(self):
        return len(self.entries)

    def done(self, target, now=None, stars=None):
        """
        The target was taken: gathered, opened, defeated

        Args:
            stars: Stars of a scored challenge won below 3, kept so the 3 star phase comes back to it
        """
        now = time.time() if now is None else now
        if self.skip is not None:
            self.skip.record_success(target.key)
        until = respawn_time(target.reborn, now, target.kind)
        taken = self.entries.get(target.key, {}).get('taken', 0) + 1
        seen = self._spot_days(target, now, 1)
        kept = {k: v for k, v in self.entries.get(target.key, {}).items() if k in KEPT}
        self.entries[target.key] = {'status': 'done', 'time': int(now), 'until': None if until == NEVER else int(until),
                                    'fails': 0, 'taken': taken, **seen, **kept}
        if stars is not None:
            self.won(target, stars)

    def won(self, target, stars, before=False):
        """
        Stars of a scored challenge: the best of all rounds counts, in the game too. Won with fewer than three it waits
        for another version of its solver, or a higher 星识等级 for a fight. Not with its chests still to be claimed.

        Args:
            before (bool): Only what the sign showed of earlier rounds, the one of now was lost
        """
        entry = self.entries.setdefault(target.key, {'status': 'skipped', 'time': int(time.time()), 'until': 0})
        entry['stars'] = max(int(stars), entry.get('stars', 0))
        if entry['stars'] < 3 and not before and not self.to_claim(target):
            entry.update({**self._solver_tries(target, entry, True), 'tries': SOLVER_TRIES})

    def race_finish(self, target):
        """
        Returns:
            str | None: One of RACE_FINISHES while the finish chests of a race stand there to be claimed
        """
        state = self.entries.get(target.key, {}).get('rewards', {}).get('race')
        return state if state in RACE_FINISHES else None

    def to_claim(self, target):
        """If a won round has chests left that a visit without another round can claim"""
        return bool(self.entries.get(target.key, {}).get('rewards', {}).get('gold') or self.race_finish(target))

    def counted(self, target):
        """
        Returns:
            bool: If the panel counts a challenge: done, won with one star or more, one of its reward chests opened, or
                its whole region is counted
        """
        # 20016 has two of its chests open and no star here, from before the stars were kept. It hid 20090, which the
        # record called done and the panel did not count: as many were missing on the panel as open here
        return (self._won(target) or self.panel_only(target)
                or bool(self.entries.get(target.key, {}).get('rewards', {}).get('opened')))

    def _won(self, target):
        entry = self.entries.get(target.key, {})
        return entry.get('status') == 'done' or entry.get('stars', 0) > 0

    def panel_only(self, target):
        """If the panel counts a challenge that is neither done nor has a star here: another round adds nothing to it"""
        return bool(self.entries.get(target.key, {}).get('panel')) and not self._won(target)

    def panel_counts(self, targets, full, now=None):
        """
        The 探索度 panel tells how many challenges of a region are finished. With all of them it tells of each: one
        without a star here was won by hand, or in a round that was taken for lost. Its stars nobody knows, so that
        and its status stay what they are.

        Args:
            targets: All challenges of a region
            full (bool): If the panel counts all of them, else it does not tell which

        Returns:
            list: Those it newly tells of
        """
        if not full:
            for target in targets:
                self.entries.get(target.key, {}).pop('panel', None)
            return []
        now = time.time() if now is None else now
        found = [t for t in targets if not self._won(t) and not self.panel_only(t)]
        for target in found:
            entry = self.entries.setdefault(target.key, {'status': 'skipped', 'time': int(now), 'until': 0})
            entry['panel'] = server_day(now)
        return found

    def _spot_days(self, target, now=0., found=None):
        """
        Which days a daily chest spot was filled: the server fills some spots of a group a day, a rotation would only
        show over days.

        Args:
            found (int | None): 1 opened, 0 looked at and empty, None to keep what is known

        Returns:
            dict: 'seen' of the entry, server day -> 1 or 0, the last SPOT_DAYS of them; {} for any other target
        """
        if target.kind != 'chest' or target.reborn != '2':
            return {}
        seen = dict(self.entries.get(target.key, {}).get('seen', {}))
        if found is not None:
            seen[str(server_day(now))] = found
        return {'seen': dict(sorted(seen.items())[-SPOT_DAYS:])} if seen else {}

    def below_three_stars(self, target):
        """
        Returns:
            bool: True for a challenge recorded done with fewer than 3 stars. A done entry without stars was
                written when DONE still required the gold chest (3 stars)
        """
        entry = self.entries.get(target.key, {})
        return entry.get('status') == 'done' and entry.get('stars', 3) < 3

    def unconfirmed(self, target):
        """
        Returns:
            bool: True for a challenge without stars that is recorded done, while nobody saw the tick on its tent
        """
        entry = self.entries.get(target.key, {})
        return (target.kind == 'minigame' and entry.get('status') == 'done'
                and not entry.get('stars') and not entry.get('counted'))

    def look_due(self, target, now=None):
        """If the tent of a done challenge is to be looked at today, see look_at()"""
        now = time.time() if now is None else now
        return self.unconfirmed(target) and self.entries[target.key].get('look') == server_day(now)

    def look_at(self, targets, now=None):
        """
        The panel misses a challenge that the record calls done: choose the tents to look at today, LOOKS_A_DAY of all
        maps. One that had no tick before comes first, then those not looked at for the longest time.

        Args:
            targets: Those of the region, the likeliest first

        Returns:
            list: The chosen ones
        """
        today = server_day(time.time() if now is None else now)
        left = LOOKS_A_DAY - sum(today in (e.get('look'), e.get('looked'), e.get('counted'))
                                 for e in self.entries.values())
        waiting = [t for t in targets if self.unconfirmed(t)
                   and today not in (self.entries[t.key].get('look'), self.entries[t.key].get('looked'))
                   and self.entries[t.key].get('unread', 0) < LOOKS_UNREAD]
        # A stop without a way to it keeps the day it was chosen for
        waiting.sort(key=lambda t: (-self.entries[t.key].get('unticked', 0),
                                    max(self.entries[t.key].get(k, 0) for k in ('looked', 'look'))))
        chosen = waiting[:max(0, left)]
        for target in chosen:
            self.entries[target.key]['look'] = today
        return chosen

    def finish_look_due(self, target, now=None):
        """If the finish chests of a won race are to be looked for today, see look_at_finish()"""
        finish = self.entries.get(target.key, {}).get('finish') if target.kind == 'minigame' else None
        return bool(finish) and finish == {'day': server_day(time.time() if now is None else now), 'look': 'due'}

    def look_at_finish(self, targets, now=None):
        """
        0.3.84 to 0.4.27 dropped the claim of finish chests that stood on a platform over her. The record does not tell
        which: every won race that may have some is looked at once, one a day.

        Args:
            targets: Races with a finish on a platform, the likeliest first

        Returns:
            RouteTarget | None: The chosen one
        """
        today = server_day(time.time() if now is None else now)
        if any(e.get('finish', {}).get('day') == today for e in self.entries.values()):
            return None
        waiting = [t for t in targets if self.entries.get(t.key, {}).get('stars', 0) > 0 and not self.to_claim(t)
                   and self.entries[t.key].get('finish', {}).get('look') != 'done']
        if not waiting:
            return None
        # One that was not reached comes after the others
        target = min(waiting, key=lambda t: self.entries[t.key].get('finish', {}).get('day', 0))
        self.entries[target.key]['finish'] = {'day': today, 'look': 'due'}
        return target

    def finish_looked(self, target, look='done'):
        """
        Args:
            look: 'done' at the finish, whatever stood there: not again. 'late' if she did not get there: another day
        """
        finish = self.entries.get(target.key, {}).get('finish', {})
        if finish.get('look') == 'due':
            finish['look'] = look

    def chests_left(self, target, count, stars=None):
        """
        How many chests of a won challenge still stand there. A fact of its own: it is done or has its stars all the
        same, and a visit for them starts no round.

        Args:
            stars (int): Of the round that earned them, if the record is to have them now
        """
        entry = self.entries.setdefault(target.key, {'status': 'skipped', 'time': int(time.time()), 'until': 0})
        old = entry.get('chests', {})
        keep = ('visits', 'until', 'before') if count and old.get('open') else ('before',)
        entry['chests'] = {'open': count, **{k: old[k] for k in keep if k in old}}
        if stars is not None and stars > entry.get('stars', 0):
            # If there turns out to be nothing it was not won, see chests_unearned()
            entry['chests']['before'] = entry.get('stars', 0)
            entry['stars'] = stars

    def fetching(self, target):
        """This visit starts no round: whatever it brings, only 'chests' may change by it"""
        self.fetched = target.key

    def chests_missed(self, target, now=None):
        """A visit for the chests did not get all of them: after half an hour, an hour, ... a day the next one"""
        now = time.time() if now is None else now
        chests = self.entries[target.key].setdefault('chests', {})
        if not chests.get('open'):
            # Nobody knows, only the look was due: another day
            chests['late'] = True
            return
        chests['visits'] = chests.get('visits', 0) + 1
        chests['until'] = int(now + min(FAILED_RETRY * 2 ** (chests['visits'] - 1), FAILED_RETRY_LONG))

    def chests_unearned(self, target):
        """No chest and no tick where a round of three stars was to have left some: it was none"""
        entry = self.entries[target.key]
        before = entry['chests'].pop('before', None)
        if before is not None:
            entry['stars'] = before
            if not before:
                del entry['stars']

    def chests_due(self, target, now=None):
        """If a visit only for chests is due, of a round won before or the look of look_at_chests()"""
        chests = self.entries.get(target.key, {}).get('chests')
        if not chests or target.kind != 'minigame':
            return False
        now = time.time() if now is None else now
        if chests.get('open'):
            return chests.get('visits', 0) < CHEST_VISITS and now >= chests.get('until', 0)
        return chests.get('look') == server_day(now) and not chests.get('late')

    def look_at_chests(self, targets, now=None):
        """
        Until 0.4.61 the record did not tell if the chests of a won challenge were opened. Each gets one look,
        LOOKS_A_DAY a day; one that was not reached comes after the others. So does one that only the panel counts, if a
        round of it was booked as lost: that one was won, then.

        Args:
            targets: Challenges whose chests stand near their tent

        Returns:
            list: The chosen ones
        """
        today = server_day(time.time() if now is None else now)
        left = LOOKS_A_DAY - sum(e.get('chests', {}).get('look') == today for e in self.entries.values())
        waiting = [t for t in targets if not self.to_claim(t)
                   and (self._won(t) or self.panel_only(t) and self.entries[t.key].get('tries'))
                   and 'open' not in self.entries[t.key].get('chests', {})
                   and self.entries[t.key].get('chests', {}).get('look') != today]
        waiting.sort(key=lambda t: self.entries[t.key].get('chests', {}).get('look', 0))
        chosen = waiting[:max(0, left)]
        for target in chosen:
            self.entries[target.key]['chests'] = {'look': today}
        return chosen

    def confirm(self, target, ticked, now=None):
        """
        The tent of a challenge was seen

        Args:
            ticked (bool | None): With the tick of a finished one, None if not readable
        """
        if not self.unconfirmed(target):
            return
        entry = self.entries[target.key]
        entry.pop('look', None)
        today = server_day(time.time() if now is None else now)
        if ticked:
            entry['counted'] = today
            entry.pop('looked', None)
            entry.pop('unticked', None)
            entry.pop('unread', None)
            return
        entry['looked'] = today
        if ticked is None:
            entry['unread'] = entry.get('unread', 0) + 1
        else:
            entry['unticked'] = entry.get('unticked', 0) + 1
            if entry['unticked'] >= LOOKS_WITHOUT_TICK:
                logger.warning(f'Route target {target.key}: recorded done, but {entry["unticked"]} looks at its tent '
                               f'found no tick, it is open again')
                del self.entries[target.key]

    def finished_before(self, target, stars=None, now=None):
        """
        The tent of a challenge she only came past has the tick: it was finished by hand, or in a round that was taken
        for lost

        Args:
            stars (int): 3 for a scored challenge, the tick means all of them

        Returns:
            bool: If it was open here. One with something left to fetch has its own visit, that one tells its end
        """
        if self.entries.get(target.key, {}).get('status') == 'done':
            self.confirm(target, True, now)
            return False
        if self.to_claim(target) or self.chests_due(target, now) or self.finish_look_due(target, now):
            return False
        self.done(target, now, stars=stars)
        self.confirm(target, True, now)
        return True

    def nobody(self, target, now=None):
        """
        A visit to a challenge looked all round and saw neither its enemies nor its chest: not lost, and not done
        either, as nothing tells that it is. Call it before failed(). After NOBODY_DAYS such days it rests
        """
        entry = self.entries.setdefault(target.key, {'status': 'failed', 'time': 0, 'fails': 0, 'until': 0})
        today = server_day(time.time() if now is None else now)
        entry['nobody'] = sorted({*entry.get('nobody', []), today})[-NOBODY_DAYS:]

    def attacked(self, target, now=None, last=False):
        """
        Wild kibo attacked before the round of a challenge began: not lost. Call it before skipped(). She comes back
        after the pause of a skipped one, and after ATTACKED_VISITS such visits the next day

        Args:
            last (bool): No other visit today, whatever was tried
        """
        entry = self.entries.setdefault(target.key, {'status': 'skipped', 'time': 0, 'until': 0})
        now = time.time() if now is None else now
        today = server_day(now)
        day, visits = entry.get('attacked', (today, 0))
        entry['attacked'] = [today, ATTACKED_VISITS if last else visits + 1 if day == today else 1]
        if self.below_three_stars(target):
            # skipped() leaves a won one as it is
            entry['until'] = max(int(now + SKIPPED_RETRY), self._attacked_until(target, now))

    def _attacked_until(self, target, now):
        """
        Returns:
            int: When to go to a challenge again that was attacked today as often as is tried, 0 if that is not so
        """
        day, visits = self.entries.get(target.key, {}).get('attacked', ('', 0))
        if day != server_day(now) or visits < ATTACKED_VISITS:
            return 0
        logger.info(f'Route target {target.key}: attacked by wild kibo before the round on {visits} visits today, '
                    f'next visit tomorrow')
        return int(next_daily_reset(now))

    def somebody(self, target):
        """An enemy or the chest of a challenge was seen: the days without any count no more"""
        self.entries.get(target.key, {}).pop('nobody', None)

    def _nobody_until(self, target, now):
        """
        Returns:
            int: When to go to a challenge again that had nobody there today, 0 if that is not so
        """
        days = self.entries.get(target.key, {}).get('nobody', [])
        if server_day(now) not in days:
            return 0
        if len(days) < NOBODY_DAYS:
            return int(next_daily_reset(now))
        logger.info(f'Route target {target.key}: nobody and no chest there on {len(days)} days, next visit in '
                    f'{NOBODY_SECONDS // 86400} days')
        return int(now + NOBODY_SECONDS)

    def failed(self, target, now=None, reached=False, tried=False, reason=None):
        """
        The target could not be reached, or was not there or could not be used on arrival (reached=True)

        Args:
            tried (bool): The solver of a challenge played it and lost, not only a visit that ended before
            reason (str): How the walk ended, or why nothing came of it there. Only one of REASONS
                (module/unreachable.py) puts the place on the list of the player
        """
        now = time.time() if now is None else now
        entry = self.entries.get(target.key, {})
        self.fetched = None
        self.finish_looked(target, 'late')
        if self.chests_due(target, now):
            self.chests_missed(target, now)
            if not tried and now < (entry.get('until') or 0):
                # Its next round was not due yet, this was a way to its chests
                return
        if self._stays_done(target):
            if self.below_three_stars(target):
                entry.update(self._solver_tries(target, entry, tried), until=int(now + FAILED_RETRY_LONG))
            return
        fails = entry.get('fails', 0) + 1
        days = set(entry.get('days', []))
        daily_chest = target.kind == 'chest' and target.reborn == '2'
        if reached and (target.kind == 'minigame' or daily_chest):
            # Reaching the board disproves a blocked approach. A failed puzzle still gets the
            # ordinary retry delay below, but cannot make the location unreachable for 14 days.
            days.clear()
        elif not (reached and target.kind in DAILY_WITHOUT_RULE):
            days.add(server_day(now))
        days = sorted(days)
        out = {'status': 'failed', 'time': int(now), 'fails': fails}
        if target.kind == 'minigame':
            out.update({k: entry[k] for k in ('rewards', 'stars', 'finish', 'chests', 'panel',
                                              'nobody', 'attacked') if k in entry})
            out.update(self._solver_tries(target, entry, tried))
        if days:
            out['days'] = days
        if entry.get('taken'):
            out['taken'] = entry['taken']
        if len(days) >= UNREACHABLE_DAYS:
            # Failed on separate days, nothing taken in between: it cannot be reached
            out.update(status='unreachable', until=int(now + UNREACHABLE_SECONDS), data=plane_data(target.plane))
            logger.warning(f'Route target {target.key} ({target.kind}) failed on {len(days)} days, '
                           f'unreachable for {UNREACHABLE_SECONDS // 86400} days or until the game data changes')
        elif fails >= MAX_FAILS:
            until = respawn_time(target.reborn, now, target.kind)
            out['until'] = int(now + FAILED_RETRY_LONG if until == NEVER else until)
        else:
            # 30 min, then an hour: a stop that keeps failing costs minutes of every pass
            out['until'] = int(now + FAILED_RETRY * 2 ** (fails - 1))
        if target.kind == 'minigame' and out['status'] != 'unreachable':
            out['until'] = max(out['until'], self._nobody_until(target, now), self._attacked_until(target, now))
        out.update(self._spot_days(target))
        if daily_chest and out['status'] != 'unreachable':
            out['until'] = min(out['until'], int(next_daily_reset(now)))
        self.entries[target.key] = out
        self._skip_failure(target, reached, reason or ('arrive_failed' if reached else 'unreachable'), now)

    def _skip_failure(self, target, reached, reason, now):
        """
        Count a failure for the list of the player: the way to it, or a chest, an egg or a node out of reach
        """
        if self.skip is None or target.kind not in KINDS or target.kind == 'chest' and target.reborn == '2':
            # Not a daily chest: which spots are filled changes from day to day
            return
        if reached and (target.kind in MET_THERE or reason not in REASONS):
            self.skip.record_success(target.key)
        elif reason in REASONS:
            self.skip.record_failure(target.key, target.plane, target.position, target.kind,
                                     target_name(target, self.skip.lang), reason, now=now)

    def left_out(self, target, now=None):
        """If a target is on the list of the player and its time is not over: nothing is to be done about it now"""
        return self.skip is not None and bool(self.skip.left_out(target.key, now))

    def failures_forget(self, keys):
        """The next route goes to these again, whatever came of them before. What was won there stays"""
        for key in keys:
            entry = self.entries.get(key, {})
            if entry.get('status') in ('failed', 'unreachable'):
                entry.update(status='failed', fails=0, until=0)
                entry.pop('days', None)

    def _stays_done(self, target):
        """A won challenge that was visited once more, for its tent or for more stars: that takes nothing away"""
        entry = self.entries.get(target.key, {})
        if 'look' in entry:
            # Not reached or not played today: the other tents have their turn first
            entry['looked'] = entry.pop('look')
        return target.kind == 'minigame' and entry.get('status') == 'done'

    def _solver_tries(self, target, entry, tried):
        """
        Returns:
            dict: 'tries', 'solver' and 'level' of the entry of a challenge after another failure
        """
        version = solver_version(target.spawner)
        same = entry.get('solver') == version and not self._stronger(target, entry)
        out = {'tries': (entry.get('tries', 0) if same else 0) + bool(tried), 'solver': version}
        level = self.player_level or entry.get('level', 0)
        if target.spawner in FIGHT_TYPES and level:
            out['level'] = level
        return out

    def _stronger(self, target, entry):
        """If a challenge with a fight was lost at a lower 星识等级"""
        return target.spawner in FIGHT_TYPES and 0 < entry.get('level', 0) < self.player_level

    def waits_for_solver(self, target):
        """
        Returns:
            bool: If the solver of a challenge lost it SOLVER_TRIES times and nothing changed since
        """
        entry = self.entries.get(target.key, {})
        return target.kind == 'minigame' and entry.get('status') != 'done' and self._tried_out(target, entry)

    def _tried_out(self, target, entry):
        return (entry.get('tries', 0) >= SOLVER_TRIES and entry.get('solver') == solver_version(target.spawner)
                and not self._stronger(target, entry))

    def more_stars(self, target, now=None):
        """
        Returns:
            bool: If a challenge won with 1 or 2 stars is worth another round: its solver has changed since
        """
        # Entries of older versions do not say which solver won them: the first one
        entry = {'solver': 1, 'tries': SOLVER_TRIES, **self.entries.get(target.key, {})}
        return (self.below_three_stars(target) and not self._tried_out(target, entry)
                and (time.time() if now is None else now) >= (entry.get('until') or 0))

    def skipped(self, target, now=None, cooldown=None, seen=True):
        """
        The target was reached and intentionally skipped (e.g. a map puzzle requiring a different Kibo element,
        or a periodic wild Kibo egg nest that is empty today).
        Rests for `cooldown` seconds (default `SKIPPED_RETRY`, or until `04:00` server reset for empty respawning
        wild egg nests) without incrementing failure days or marking permanently unreachable.

        Args:
            cooldown (float): Seconds to rest; a node with one is not known to be empty, today does not count
            seen (bool): False if nobody looked at a daily chest spot, its group was finished
        """
        now = time.time() if now is None else now
        fetched, self.fetched = self.fetched, None
        self.finish_looked(target, 'late')
        if self.chests_due(target, now):
            self.chests_missed(target, now)
        if fetched == target.key or self._stays_done(target):
            return
        if self.skip is not None and cooldown is None:
            self.skip.record_success(target.key)
        empty = set(self.entries.get(target.key, {}).get('empty', []))
        if cooldown is None:
            if getattr(target, 'kind', '') == 'chest' and getattr(target, 'reborn', '') == '2':
                # Empty daily spawn location. Revisit at reset, never count it as opened.
                until = int(next_daily_reset(now))
            elif target.kind == 'kibo_egg' and target.reborn == WILD_EGG_CYCLE:
                until = int(respawn_time(target.reborn, now, target.kind))
            elif getattr(target, 'kind', '') == 'kibo_egg' and getattr(target, 'reborn', ''):
                until = max(int(now + SKIPPED_RETRY), int(next_daily_reset(now)))
            elif target.kind in DAILY_WITHOUT_RULE:
                # A kibo that no card catches: the next one there
                until = max(int(now + SKIPPED_RETRY), int(respawn_time(target.reborn, now, target.kind)))
            elif target.kind in GATHER_KINDS and target.reborn:
                # A node somebody took, it is back when it would be after that
                until = max(int(now + SKIPPED_RETRY), int(respawn_time(target.reborn, now, target.kind)))
                empty.add(server_day(now))
                if len(empty) >= EMPTY_DAYS:
                    until = max(until, int(now + EMPTY_SECONDS))
            else:
                until = int(now + SKIPPED_RETRY)
        else:
            until = int(now + cooldown)
            empty.discard(server_day(now))
        entry = self.entries.get(target.key, {})
        out = {'status': 'skipped', 'time': int(now), 'until': until}
        if getattr(target, 'kind', '') == 'minigame':
            out.update({k: entry[k] for k in ('rewards', 'stars', 'tries', 'solver', 'level', 'finish', 'chests',
                                              'panel', 'nobody', 'attacked') if k in entry})
            out['until'] = max(until, self._nobody_until(target, now), self._attacked_until(target, now))
            if len(out.get('nobody', ())) >= NOBODY_DAYS:
                out.update(self._solver_tries(target, entry, False))
        if entry.get('days'):
            out['days'] = list(entry['days'])
        if entry.get('taken'):
            out['taken'] = entry['taken']
        if empty:
            out['empty'] = sorted(empty)[-EMPTY_DAYS:]
        out.update(self._spot_days(target, now, 0 if seen else None))
        self.entries[target.key] = out

    def available(self, target, now=None):
        """
        Returns:
            bool: True if the target is not in the record or has respawned; an unreachable one again once the game
                data of its plane or the solver of the challenge changed; a challenge its solver keeps losing only
                once that changed. One the player has left out waits for the time he set, no longer and no shorter;
                a look at a tent or at chests is due all the same
        """
        now = time.time() if now is None else now
        entry = self.entries.get(target.key)
        if entry is None:
            # The panel takes a failure back every day, for the list of the player that is no other place
            return not self.left_out(target, now)
        if self.finish_look_due(target, now) or self.chests_due(target, now):
            return True
        if self.waits_for_solver(target):
            return False
        if entry.get('status') == 'done' and target.kind == 'minigame':
            return self.more_stars(target, now) or self.look_due(target, now)
        if entry.get('status') == 'unreachable':
            if entry.get('data', '') != plane_data(target.plane):
                return True
            if target.kind == 'minigame' and entry.get('solver') != solver_version(target.spawner):
                return True
        if (entry.get('status') in ('failed', 'skipped') and len(entry.get('nobody', ())) >= NOBODY_DAYS
                and entry.get('solver') != solver_version(target.spawner)):
            # failed() and skipped() write the version that was there
            return True
        left_out = self.skip.left_out(target.key, now) if self.skip is not None else None
        if left_out:
            return False
        if (left_out is False and entry.get('status') in ('failed', 'unreachable')
                and entry.get('time', 0) < self.skip.entries[target.key]['retry_at_ts']):
            # Not tried since. A walk after it that ended in a fight does not count for the list, its own wait does
            return True
        until = entry.get('until')
        if target.kind == 'kibo_egg' and target.reborn == WILD_EGG_CYCLE and entry.get('status') in ('done', 'skipped'):
            recorded_at = entry.get('time')
            if isinstance(recorded_at, (int, float)) and recorded_at > 0:
                until = respawn_time(target.reborn, recorded_at, target.kind)
        if until is None:
            return False
        return now >= until

    def filter(self, targets, now=None):
        """Targets that are available now"""
        now = time.time() if now is None else now
        return [t for t in targets if self.available(t, now)]

    def weight(self, target):
        """
        How much a target is worth planning for: 1.5 taken before, 1 unknown, 0.6 failed on a day since it was last
        taken (and not unreachable yet)
        """
        entry = self.entries.get(target.key, {})
        if entry.get('days'):
            return 0.6
        if entry.get('taken'):
            return 1.5
        return 1.

    def summary(self, targets, now=None):
        """
        Returns:
            dict: Counts of the targets: available, waiting (taken or failed, not back yet), unreachable, known
                (taken at least once before)
        """
        now = time.time() if now is None else now
        out = {'available': 0, 'waiting': 0, 'unreachable': 0, 'known': 0}
        for target in targets:
            entry = self.entries.get(target.key, {})
            if self.available(target, now):
                out['available'] += 1
            elif entry.get('status') == 'unreachable':
                out['unreachable'] += 1
            else:
                out['waiting'] += 1
            if entry.get('taken'):
                out['known'] += 1
        return out

    def prune(self, now=None):
        """
        Drop the entries of an older record that only said a target was taken; a target taken by this version keeps
        its entry when it is back (available again), its count makes weight()
        """
        now = time.time() if now is None else now
        for key in list(self.entries):
            entry = self.entries[key]
            if entry['status'] == 'done' and entry.get('until') is not None and now >= entry['until'] \
                    and not entry.get('taken'):
                del self.entries[key]

    def save(self, now=None):
        self.prune(now)
        self.file.save({'targets': dict(sorted(self.entries.items()))})
        if self.skip is not None:
            self.skip.save()
