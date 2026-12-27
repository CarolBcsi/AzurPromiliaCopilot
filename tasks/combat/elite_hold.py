"""
Nothing is hit near an elite or a boss before its name is known, also while its bar does not show: one of the open world
may be 异色 / 星彩, and only the name over its bar tells. BossNames waits from the first look at the bar on. Before that
any other enemy's red bar, the COMBO counter or native auto battle is a fight for field_fight(), and what is meant for
that enemy may reach the elite beside it.

Near is by its own place, the battle field of its row (battleRadius, 20 to 32 m): it walks up to 6 m about its place
and turns back at the edge. Until 12-13, 42 of the 85 fights of the logs in there with a hit began before the bar was
read, 0.6 to 10 s before it. Away from all of these places only the plate over a head, `Lv.63 ELITE`, tells of an elite:
3 of 472 fights, each at an ordinary camp and in the middle of the fight.

She does not stand there and take it: when she is hit, or no bar comes, she goes out of the battle field. What comes
after her is fought there.
"""
import math
import re
from dataclasses import dataclass

from alasio.logger import logger

from tasks.world.keywords import WorldBoss

# Seconds a bar may take after the first sign of a fight. In the logs it came within 5 s, but for one boss that was not
# near yet (9.6 s)
BAR_SECONDS = 6.
# Own HP lost meanwhile, as a share, that ends the wait
HURT = .03
# Ways out of a battle field before the fight is left (she may run back into it after an enemy), and metres beyond its
# edge, her place on the map is a metre off
OUT_TRIES = 2
OUT_SPARE = 3.
_LEVEL_RE = re.compile(r'L[VY]\W?(\d{1,2})(?!\d)', re.I)


@dataclass(frozen=True)
class ProvenEnemy:
    """Enemies whose plain name the caller read on their own plates: the plate of an elite there is one of them"""
    # As they were read, for the log
    names: tuple
    levels: tuple
    # World (x, z) of their place, and metres about it
    place: tuple
    metres: float

    def covers(self, text, here):
        """
        Args:
            text (str): The plate, `Lv.63ELITE`
            here (tuple[float, float] | None): Her place

        Returns:
            bool: If it is surely one of them
        """
        level = _LEVEL_RE.search(text)
        return (level is not None and int(level.group(1)) in self.levels
                and here is not None and math.dist(here, self.place) <= self.metres)


def elite_field(plane, here, spare=0.):
    """
    Args:
        plane (int):
        here (tuple[float, float]):
        spare (float): Metres beyond its edge that count too

    Returns:
        WorldBoss | None: The elite or boss of the open world in whose battle field this is, the nearest one
    """
    inside = [(math.dist(boss.position, here), boss.id) for boss in WorldBoss.instances.values()
              if boss.plane_id == plane and math.dist(boss.position, here) <= boss.battle_radius + spare]
    return WorldBoss.instances[min(inside)[1]] if inside else None


class EliteHold:
    """
    One look() per look of field_fight() that shows a fight, after BossNames had its look:

        order = hold.look(now, hp)      # '' to fight, 'wait' to press nothing, 'out' to go out of its battle field,
                                        # 'leave' to give the fight up
        if order == 'out': hold.went()  # Once she is out
    """

    def __init__(self, task, names, boss=None, proven=None):
        """
        Args:
            task (FieldCombat):
            names (BossNames): Of this fight
            boss (WorldBoss | None): The one she came for
            proven (ProvenEnemy | None):
        """
        self.task = task
        self.names = names
        self.boss = boss
        self.proven = proven
        # The name of the boss of this fight was read as often as needed
        self.named = False
        # First look of this wait, and her own HP at best since then
        self.since = self.hp = None
        self.outs = 0
        # She went away from an elite that only its plate told of: what still fights her then is fought back
        self.plate_done = False

    def look(self, now, hp):
        """
        Args:
            now (float): time.time()
            hp (float | None): Own HP, None if its bar is not read

        Returns:
            str: '', 'wait', 'out' or 'leave'
        """
        # In a quest BossNames had its own wait for the bar that shows
        if not self.named and (self.names.confirmed if self.names.strict else self.names.first):
            self.named = True
            logger.attr('EliteName', f'{"、".join(self.names.names) or "not read"}, known '
                                     f'{now - (self.since or self.names.first):.1f} s after the first sign of it, '
                                     f'nothing was hit near it before')
        if self.named:
            return ''
        near = self.task.field_elite_near(self.boss)
        if near is None and not self._is_plate():
            self.since = self.hp = None
            return ''
        if self.since is None:
            self.since = now
            logger.info(f'Near {near.cn}, its name is not known yet: nothing is hit' if near is not None else
                        f'{self.names.elite} is over the head of an elite, its name is not known: nothing is hit')
        if hp is not None:
            self.hp = max(self.hp or 0., hp)
        hurt = hp is not None and self.hp - hp >= HURT
        if not hurt and now - self.since < BAR_SECONDS:
            return 'wait'
        if not self.names.strict:
            # The quest goes on only with this fight
            self.named = True
            return ''
        why = (f'生命 {self.hp:.0%} 掉到 {hp:.0%}', f'HP {self.hp:.0%} to {hp:.0%}') if hurt else (
            f'{BAR_SECONDS:.0f} 秒没有血条', f'no bar for {BAR_SECONDS:.0f} s')
        who = near.cn if near is not None else self.names.elite
        if self.outs >= OUT_TRIES:
            logger.warning(f'{who}：名字还不知道，可能是异色/特殊奇波，不打，离开（{why[0]}） / '
                           f'Its name is not known, back in its battle field once more, left ({why[1]})')
            return 'leave'
        logger.warning(f'{who}：名字还不知道，可能是异色/特殊奇波，不打，先离开它的地盘（{why[0]}） / '
                       f'Its name is not known, nothing is hit, out of its battle field ({why[1]})')
        return 'out'

    def went(self):
        """
        She is out of the battle field
        """
        self.outs += 1
        self.since = self.hp = None
        self.plate_done = self.plate_done or bool(self.names.elite)

    def _is_plate(self):
        """
        Returns:
            bool: If the plate of an elite was seen in this fight that is not proven
        """
        text = self.names.elite
        if not text or self.plate_done:
            return False
        return self.proven is None or not self.proven.covers(text, self.task.field_here())
