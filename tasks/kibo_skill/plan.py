"""
Decisions of KiboSkill: which kibo cast their skill for the 星临图志 survey tasks, from the game data and the
account's codex.

Every species has the chain 累计释放<kibo>主动战斗技能 3 / 10 / 15 / 25 / 50 次 (tasks/kibo_skill/survey.py). Each
task is TASK_EXP survey exp, so the first one is 3 casts for 10 exp and the last one 25 casts for 10 exp: the cheap
tiers of many species come before the expensive ones of a few. Ties go to the species whose survey level pays more
尤尼 per exp (the level band of the detail page, 下一等级(a/b)).

The progress of each species is read from its detail page and kept in config/<name>.kiboskill.json. Casts done by the
task count up in it, but only the page says what the game counted: it is read again before the species is cast with once
more, and nothing is done before the page says so. Until 0.4.77 a chain was done by the own count and never read again.
"""
from dataclasses import dataclass
from typing import Dict, Optional

from module.config.config_file import ConfigFile
from tasks.kibo_skill.survey import LEVEL_EXP, LEVEL_UNI, SKILL_TIERS, TASK_EXP

# Squad slots, one kibo each
SLOTS = 3
# A batch goes on to the next task of a species when it takes at most this many more casts
EXTEND_CASTS = 7
# Times a day the task comes back after 编队 was refused
RETRY_LIMIT = 3
# Batches in a row whose casts the codex did not count at all, then the species gets one try a day of the first tier
MISS_LIMIT = 2
MISS_CASTS = SKILL_TIERS[0]


def band_rate(need):
    """
    尤尼 per survey exp of the levels whose step is `need` exp (10, 20 or 30), the mean of their rewards.

    Args:
        need (int): b of 下一等级(a/b), 0 at the top level

    Returns:
        float: 0 if no level pays on that step (the top level)
    """
    pays = [LEVEL_UNI[i + 1] / exp for i, exp in enumerate(LEVEL_EXP) if exp == need]
    return sum(pays) / len(pays) if pays else 0.


# An unread level counts as the lowest band
UNKNOWN_RATE = band_rate(min(LEVEL_EXP))


@dataclass
class SkillProgress:
    """The skill chain of one species as its detail page shows it"""
    species: int
    # Casts counted, a of a/N
    casts: int = 0
    # Casts the current task asks for, N of a/N
    tier: int = SKILL_TIERS[0]
    # The whole chain is done (the 50 card with its check)
    done: bool = False
    # 下一等级(a/b), b is 0 at the top level and unknown before a read
    exp: int = 0
    need: Optional[int] = None
    # The page was read; False for a species assumed at 0/3
    read: bool = False
    # The page was read since the last cast
    checked: bool = False
    # Casts since the page was read, batches in a row of which it did not count one, and the day of the last cast
    pending: int = 0
    missed: int = 0
    day: str = ''

    @property
    def cost(self):
        """Casts to the next task"""
        return max(self.tier - self.casts, 1)

    @property
    def rate(self):
        """尤尼 per survey exp at the current level"""
        return UNKNOWN_RATE if self.need is None else band_rate(self.need)

    @property
    def worth(self):
        """
        Returns:
            bool: If a cast still pays: a task is left and the survey level is not the top one
        """
        return not self.done and self.need != 0

    @property
    def priority(self):
        """尤尼 one cast brings, on average up to the next task"""
        return TASK_EXP * self.rate / self.cost

    @property
    def total(self):
        """Casts of the whole chain so far"""
        return SKILL_TIERS[-1] if self.done else self.casts

    def cast(self, count=1, day=''):
        """
        Count casts done by the task, on to the next task when one is reached. The last one is done when its page says
        so: a cast that the game did not count would leave the chain at 49/50 for good.
        """
        if count:
            self.checked = False
            self.pending += count
            self.day = day
        self.casts += count
        while self.casts >= self.tier and self.tier != SKILL_TIERS[-1]:
            self.tier = SKILL_TIERS[SKILL_TIERS.index(self.tier) + 1]
        self.casts = min(self.casts, SKILL_TIERS[-1])

    def uncount(self):
        """Take the casts since the last read back: their page could not be read, and they may be another species'"""
        self.casts = max(self.casts - self.pending, 0)
        self.tier = next((t for t in SKILL_TIERS if t > self.casts), SKILL_TIERS[-1])
        self.pending, self.checked = 0, False

    def follow(self, before):
        """
        This one was read from the page, `before` is what was known of the species.

        Args:
            before (SkillProgress):
        """
        self.checked, self.day, self.missed = True, before.day, before.missed
        if before.pending:
            counted = self.total > before.total - before.pending
            self.missed = 0 if counted else before.missed + 1

    def rests(self, day):
        """
        Returns:
            bool: If its casts did not count in the last batches and it had its try today
        """
        return self.missed >= MISS_LIMIT and self.day == day

    def to_dict(self):
        return dict(casts=self.casts, tier=self.tier, done=self.done, exp=self.exp, need=self.need, read=self.read,
                    checked=self.checked, pending=self.pending, missed=self.missed, day=self.day)

    @classmethod
    def from_dict(cls, species, row):
        return cls(species=int(species), casts=int(row.get('casts', 0)), tier=int(row.get('tier', SKILL_TIERS[0])),
                   done=bool(row.get('done', False)), exp=int(row.get('exp', 0)), need=row.get('need'),
                   read=bool(row.get('read', False)), checked=bool(row.get('checked', False)),
                   pending=int(row.get('pending', 0)), missed=int(row.get('missed', 0)), day=str(row.get('day', '')))


def parse_counter(text):
    """
    a/N under the text of the skill task. OCR reads the slash as a 1 now and then ('013' for 0/3, '213' for 2/3), on the
    JP client as a 7 ('073').

    Returns:
        tuple[int, int] | None: (casts, tier), None if no counter of a skill tier is in the text
    """
    text = ''.join(ch for ch in str(text) if ch.isdigit() or ch == '/')
    if '/' in text:
        a, _, b = text.rpartition('/')
        a = a.split('/')[-1]
        if a.isdigit() and b.isdigit() and int(b) in SKILL_TIERS and int(a) <= int(b):
            return int(a), int(b)
        return None
    for slash in '17':
        for tier in sorted(SKILL_TIERS, key=lambda t: -len(str(t))):
            tail = f'{slash}{tier}'
            if text.endswith(tail) and len(text) > len(tail):
                a = text[:-len(tail)]
                if int(a) <= tier:
                    return int(a), tier
    return None


class SkillRecord:
    """config/<name>.kiboskill.json: the skill chain of the species read or cast with"""

    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        data = file.load()
        self.species: Dict[int, SkillProgress] = {
            int(k): SkillProgress.from_dict(k, v) for k, v in (data.get('species') or {}).items()}
        self.day = data.get('day', '')
        self.seconds = float(data.get('seconds', 0))
        # Times the task came back later today, 编队 was refused
        self.retries = int(data.get('retries', 0))

    @classmethod
    def for_config(cls, config_name):
        return cls(ConfigFile(config_name, 'kiboskill'))

    def get(self, species):
        """
        Returns:
            SkillProgress: The known progress, or a species assumed at 0/3 that was never read
        """
        species = int(species)
        if species not in self.species:
            return SkillProgress(species=species)
        return self.species[species]

    def set(self, progress):
        self.species[progress.species] = progress

    def spend(self, day, seconds):
        """Seconds of casting today, the time budget of the day"""
        self._day_set(day)
        self.seconds += seconds

    def _day_set(self, day):
        if self.day != day:
            self.day, self.seconds, self.retries = day, 0., 0

    def retry(self, day):
        """
        Returns:
            bool: If the task may come back today, counted; RETRY_LIMIT times a day
        """
        self._day_set(day)
        if self.retries >= RETRY_LIMIT:
            return False
        self.retries += 1
        return True

    def spent(self, day):
        return self.seconds if self.day == day else 0.

    def save(self):
        self.file.save({
            'species': {str(k): v.to_dict() for k, v in sorted(self.species.items())},
            'day': self.day,
            'seconds': round(self.seconds),
            'retries': self.retries,
        })


def choose(record, at_hand, count=SLOTS, day=''):
    """
    The species to cast with next.

    Args:
        record (SkillRecord):
        at_hand (Iterable[int]): Species with a kibo at hand (not at work, not ridden)
        count (int): How many
        day (str): The server day, for SkillProgress.rests()

    Returns:
        list[SkillProgress]: Highest priority first, the fewest casts to the next task on a tie
    """
    candidates = [record.get(s) for s in sorted(set(at_hand))]
    candidates = [p for p in candidates if p.worth and not p.rests(day)]
    candidates.sort(key=lambda p: (-p.priority, p.cost, p.species))
    return candidates[:count]


def unchecked(record, at_hand):
    """
    Returns:
        list[int]: Species at hand that are done by the record, but not by a page read since the last cast: those of the
            versions up to 0.4.77, which counted for themselves
    """
    return [s for s in sorted(set(at_hand)) if record.get(s).done and not record.get(s).checked]


def goals(targets):
    """
    Casts each target gets in this batch: up to its next task, then on through the tasks that take at most
    EXTEND_CASTS more casts. A batch costs about 3 minutes of kibo changes and codex reads besides the casts (live
    12-19: 3 casts a 45 s stage visit), the 7 casts of 3/10 and the 5 of 10/15 pay about as well as a new batch, the
    10 and 25 of the last two tasks are left for when the cheap tasks are done.

    Args:
        targets (List[SkillProgress]):

    Returns:
        dict[int, int]: species -> casts wanted
    """
    out = {}
    for p in targets:
        index = SKILL_TIERS.index(p.tier)
        goal = p.tier
        for prev, tier in zip(SKILL_TIERS[index:], SKILL_TIERS[index + 1:]):
            if tier - prev > EXTEND_CASTS:
                break
            goal = tier
        out[p.species] = max(goal - p.casts, 1)
        if p.missed:
            # The page did not count the last ones: a few, then it is read again
            out[p.species] = min(out[p.species], MISS_CASTS)
    return out
