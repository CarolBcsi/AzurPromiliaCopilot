"""
What each kind of open-world challenge has come to: so a pass starts with the kinds that work, and a kind that
fails over and over rests until the next server day instead of eating the pass (every try is a walk, a fight and
a minute or two). A kind that the present version of its solver nearly always loses gets one try a day until that
version changes: from 12-25 to 12-27 the tries after the first of such kinds took 33 to 40 minutes a day.

One small JSON file next to the route record (config/<config name>.minigame_stats.json):
    {"12": {"done": 3, "failed": 9, "version": 3, "won": 1, "lost": 2, "spots": {"10221": 1},
            "day": "20814", "failed_today": 2, "done_today": 0, "seconds_today": 260, "by_hand": false}, ...}
"done" and "failed" are of all times, for the order. "won", "lost" and "spots" are of the present solver version.

Nothing is written into the solvers: they return DONE / FAILED / SKIP as before, collect_minigame() tells the
stats, sweep_easy_to_hard() asks for the order.
"""
from typing import Iterable, List, Optional

from module.config.config_file import ConfigFile
from tasks.explore.solver_versions import solver_version
from tasks.map.route.record import server_day

# A kind that failed this many times today without one clear rests until the next server day
REST_AFTER_FAILS = 6
# A solver version loses its kind with no win in this many rounds
LOSING_ROUNDS = 6
# or with less than this share of wins in this many
LOSING_ROUNDS_WITH_WINS = 20
LOSING_SHARE = .1
# Such a kind rests after one lost round a day, or after this long on visits that won nothing: a walk that gets stuck
# and a sign that offers no round are no tries, but they take minutes as well
LOSING_SECONDS = 600.


def stats_file(config_name: str) -> ConfigFile:
    return ConfigFile(config_name, 'minigame_stats')


class MinigameStats:
    def __init__(self, file: Optional[ConfigFile] = None):
        # Without a file the stats live for this run only
        self.file = file
        data = file.load() if file is not None else {}
        self.types = {int(k): v for k, v in data.get('types', {}).items()}

    @classmethod
    def for_config(cls, config_name: str) -> 'MinigameStats':
        return cls(stats_file(config_name))

    def _entry(self, ptype: int, now: float) -> dict:
        day, version = str(server_day(now)), solver_version(ptype)
        entry = self.types.setdefault(int(ptype), {'done': 0, 'failed': 0})
        if entry.get('version') != version:
            # Another solver, or a file from before the versions were kept: full tries again, also today
            entry.update(version=version, won=0, lost=0, spots={}, day=None)
        if entry.get('day') != day:
            entry.update(day=day, failed_today=0, done_today=0, seconds_today=0, by_hand=False)
        return entry

    def record(self, ptype: int, done: bool, now: float, more_stars: bool = False):
        """
        Args:
            done: If the round won something: a star, or the tick on the tent
            more_stars: If a lost round was for more stars at a challenge won before. It cost its time today, but does
                not tell that the solver loses this kind
        """
        entry = self._entry(ptype, now)
        if done:
            entry['done'] += 1
            entry['won'] += 1
            entry['done_today'] += 1
            return
        entry['failed_today'] += 1
        if not more_stars:
            entry['failed'] += 1
            entry['lost'] += 1

    def spent(self, ptype: int, seconds: float, now: float):
        """The time of a visit that won nothing, the way included"""
        self._entry(ptype, now)['seconds_today'] += int(max(0, seconds))

    def full_tries(self, now: float):
        """The player asked for the challenges again: no kind is held back today"""
        for ptype in self.types:
            self._entry(ptype, now).update(failed_today=0, seconds_today=0, by_hand=True)

    def is_losing(self, ptype: int, now: float) -> bool:
        """If the present solver version nearly always loses this kind, and the player did not ask for it today"""
        entry = self._entry(ptype, now)
        rounds = entry['won'] + entry['lost']
        return not entry['by_hand'] and (
            not entry['won'] and rounds >= LOSING_ROUNDS
            or rounds >= LOSING_ROUNDS_WITH_WINS and entry['won'] < LOSING_SHARE * rounds)

    def one_spot(self, targets: list, record, now: float):
        """
        Where the one try of a losing kind goes: to a challenge without a star before one that only lacks some, then to
        the one with the fewest tries of this solver version. Being chosen counts too, so that a spot without a way to
        it does not keep the try from the others.

        Args:
            targets (list[RouteTarget]): Of one kind, where a round can be played now
            record (RouteRecord):

        Returns:
            RouteTarget:
        """
        entry = self._entry(targets[0].spawner, now)

        def order(target):
            known = record.entries.get(target.key, {})
            tries = known.get('tries', 0) if known.get('solver') == entry['version'] else 0
            return record.counted(target), max(tries, entry['spots'].get(str(target.ref), 0))

        target = min(targets, key=order)
        entry['spots'][str(target.ref)] = entry['spots'].get(str(target.ref), 0) + 1
        return target

    def score(self, ptype: int) -> float:
        """Share of the tries that cleared, a kind not tried yet counts as a coin toss"""
        entry = self.types.get(int(ptype), {})
        done, failed = entry.get('done', 0), entry.get('failed', 0)
        return (done + 1) / (done + failed + 2)

    def resting(self, ptype: int, now: float) -> bool:
        entry = self._entry(ptype, now)
        if entry['done_today']:
            return False
        if self.is_losing(ptype, now):
            return entry['failed_today'] > 0 or entry['seconds_today'] >= LOSING_SECONDS
        return entry['failed_today'] >= REST_AFTER_FAILS

    def order(self, tiers: Iterable[Iterable[int]], now: float) -> List[int]:
        """
        The kinds of every tier, those that work first, the easy tiers first among equals, resting kinds left out.
        """
        ranked = []
        for tier, kinds in enumerate(tiers):
            for ptype in kinds:
                if not self.resting(ptype, now):
                    ranked.append((-self.score(ptype), tier, ptype))
        return [ptype for _, _, ptype in sorted(ranked)]

    def save(self):
        if self.file is None:
            return
        self.file.save({'version': 1, 'types': {str(k): v for k, v in sorted(self.types.items())}})
