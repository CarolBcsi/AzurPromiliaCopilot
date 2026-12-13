"""Limit a single follow-up during a measured displacement on the T23 defence."""
import math

from alasio.logger import logger

from module.base.lang import game_lang
from tasks.combat.field import FIELD_SWITCH_HP


class GuardPace:
    """Keep the original controller in charge of all decisions, including defensive swaps."""

    def __init__(self, spec, anchor, radius):
        self.enabled = (spec.id in (20396, 20355) and spec.plane == 101000 and spec.type == 23
                        and game_lang() == 'cn' and 4.1 <= radius <= 4.3)
        self.anchor = anchor[:2]
        self.radius = radius
        self.recent = []
        self.limited = None

    def record(self, now, action):
        if self.enabled:
            self.recent.append((now, action))
            self.recent = self.recent[-2:]

    def limit(self, ui, previous, now, fix, bars):
        """Only called for a frame that already passed the wave, health, enemy and Kibo checks."""
        if not self.enabled or not self.recent:
            return False
        stamp, action = self.recent[-1]
        if (previous is None or previous[0] != stamp or not .1 <= now - stamp <= 1.5
                or not bars or not fix.local or fix.plane != 101000 or fix.position is None
                or not (fix.similarity >= .68 and fix.inlier >= .42)):
            # A quiet, interrupted or returning frame breaks the sequence.
            self.recent.clear()
            return False
        if self.limited is not None and now - self.limited < 2.5:
            return False
        before = math.dist(previous[1], self.anchor)
        gap = math.dist(fix.position, self.anchor)
        if not (before <= self.radius and gap <= self.radius):
            return False
        # 20396 03:20:17.81: ultimate at 2.5m, skill at 3.2m, two
        # returns from >5m. Only limit a continuing outward movement.
        outward = (action in ('ultimate', 'switch', 'skill') and now - stamp <= 1.
                   and gap >= .7 * self.radius and gap - before >= .5)
        # 03:20:24.03: skill, follow-up, switch within 1.25s. Both
        # skill and switch were at 1.6m. The next six return steps
        # left the scarecrow without normal coverage for 13.53 seconds.
        chain = (len(self.recent) == 2 and self.recent[0][1] == 'skill' and action == 'followup'
                 and now - self.recent[0][0] <= 1.6 and gap >= 1.4 and gap >= before - .25)
        # 20355 switched twice at 3.8–4.0m after a basic attack. Avoid
        # repeating this on every attack when standing near the edge.
        edge = (action == 'attack' and gap >= .89 * self.radius and gap >= before - .2
                and now - stamp >= .8)
        if not (outward or chain or edge):
            return False
        # Never replace the player's rotation, a telegraphed counter,
        # a dodge, or a low-health response with the light-input branch.
        if (getattr(ui, '_control_rotation_runner', None) is not None or not ui.is_combo()
                or not ui.is_hp_bar() or not FIELD_SWITCH_HP < ui.hp_ratio() <= 1.
                or ui.control_detect_telegraph() != 'none'):
            return False
        self.limited = now
        self.recent.clear()
        logger.info(f'T23: spacing the next action after {action}, guard distance {before:.1f} -> {gap:.1f}m')
        return True
