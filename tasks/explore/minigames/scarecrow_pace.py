"""Limit a single follow-up during a measured displacement on the T23 defence."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.combat.enemy import EnemyBar
from tasks.combat.field import ENEMY_TOP_BAR_Y, FAR_BAR_HEIGHT, FIELD_SWITCH_HP
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


# The two single-bar positions where a second input closely followed
# a skill. They share neither the outward drift nor the earlier chain.
_AFTER_SKILL = {20395: (417.27, 598.01), 20351: (696.79, 600.59)}


def _passed_centre(start, end, anchor, radius):
    """A dash may have passed the post even when the new distance is smaller."""
    # PL20395 15:07:25–26: 3.96 -> 2.37 m looked like an approach.
    # The 5.91 m movement passed within 1.08 m of the post, and the
    # switch that followed left the player at 4.83, then 6.11 m.
    length = math.dist(start, end)
    if not radius <= length <= 2. * radius:
        return False
    dx, dz = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    x, z = end[0] - anchor[0], end[1] - anchor[1]
    past = dx * x + dz * z
    return (.45 * radius <= past <= length - .25 * radius and abs(dx * z - dz * x) <= .3 * radius)


class GuardPace:
    """Keep the original controller in charge of all decisions, including defensive swaps."""

    def __init__(self, spec, anchor, radius):
        self.spec_id = spec.id
        self.layout = (spec == minigame_spec(spec.id) and 4.19 <= radius <= 4.20
                       and [spec.object_world_pos(o) for o in spec.objects_by_tag('dummy')] == [anchor])
        self.after_skill = _AFTER_SKILL.get(spec.id) if self.layout else None
        self.sequence = spec.id in (20396, 20355)
        self.enabled = ((self.sequence or self.layout) and spec.plane == 101000 and spec.type == 23
                        and game_lang() == 'cn' and 4.1 <= radius <= 4.3)
        self.anchor = anchor[:2]
        self.radius = radius
        self.recent = []
        self.last_motion = None
        self.limited = None
        self.started = None
        self.settling = None
        self.departure = self.stopped = None

    def reset_return(self):
        self.settling = None
        self.departure = self.stopped = None

    def interrupt_return(self):
        """Break a pair across a lost HUD or cone without extending the settling deadline."""
        self.stopped = None
        if self.settling is not None:
            self.settling = self.settling[0], None

    def _after_dash(self, fix, image, now):
        """Let the camera and player settle after a skill or a character's entry."""
        # 20396 21:38:10: a return issued at 4.45 m arrived while
        # the skill was still moving to 8.69 m and turning 36 degrees.
        # 20393 22:02:26: 7.11 -> 7.23 -> 8.22 -> 8.83 m.
        # After switching, 20394 went from 4.55 to 8.18 m and 20395's
        # view changed 22 degrees after the first apparent return fix.
        if self.settling is None:
            if self.last_motion is None or not 0. <= now - self.last_motion[0] <= 2.8:
                return True
            start = now
            last = None
            logger.info(f'T23 pl={self.spec_id}: wait after {self.last_motion[1]} at {fix.position}, '
                        f'view {fix.camera:.0f}°')
        else:
            start, last = self.settling
        if (now - start > 3.5 or math.dist(fix.position, self.anchor) > 14.
                or getattr(image, 'shape', None) != (720, 1280, 3)):
            return None
        if not (fix.similarity >= .88 and fix.inlier >= .55):
            self.settling = start, None
            return False
        sample = image[120:540:8, 240:1060:8]
        if last and .22 <= now - last[0] <= 1.5 and math.dist(fix.position, last[1]) <= .22:
            if (abs(angle_diff(fix.camera, last[2])) <= 6.
                    and np.count_nonzero(cv2.absdiff(sample, last[3]).max(axis=2) > 20) >= 8):
                logger.info(f'T23 pl={self.spec_id}: settled after {self.last_motion[1]} at {fix.position}, '
                            f'view {fix.camera:.0f}° after {now-start:.2f}s')
                self.settling = None
                return True
        if (not last or now - last[0] >= .22 or math.dist(fix.position, last[1]) > .22
                or abs(angle_diff(fix.camera, last[2])) > 6.):
            self.settling = start, (now, fix.position, fix.camera, sample.copy())
        return False

    def returning(self, fix, image, now):
        """A wrong-way pulse must not turn into a series of longer runs away from the post."""
        if not self.layout or not self.enabled:
            return True
        if not math.isfinite(fix.camera) or not all(map(math.isfinite, fix.position)):
            self.interrupt_return()
            return False
        if self.departure is None:
            settled = self._after_dash(fix, image, now)
            if settled is not True:
                return settled
        p = fix.position
        distance = math.dist(p, self.anchor)
        if self.departure and distance > self.departure[0] + .6:
            # 20:35:08: four identical headings took the player from
            # 7.4 to 21.9m. On the other hand, at 08:16:06 the cone
            # turned 168° and two new east-facing readings brought the
            # player back. Reacquire the view after a moving skill.
            if (getattr(image, 'shape', None) != (720, 1280, 3) or fix.similarity < .88 or fix.inlier < .55
                    or distance > 14. or now - self.departure[2] > 4.5):
                return None
            heading = angle_diff(bearing(p, self.anchor), fix.camera)
            sample = image[120:540:8, 240:1060:8]
            last, self.stopped = self.stopped, (now, p, fix.camera, sample.copy())
            if (not last or not .1 <= now - last[0] <= 1.5 or math.dist(p, last[1]) > .35
                    or abs(angle_diff(fix.camera, last[2])) > 8.
                    or np.count_nonzero(cv2.absdiff(sample, last[3]).max(axis=2) > 20) < 8
                    or abs(angle_diff(heading, self.departure[1])) < 24.):
                return False
        self.departure = distance, angle_diff(bearing(p, self.anchor), fix.camera), now
        self.stopped = None
        return True

    def incoming_flier(self, ui, fix, bars):
        """Keep a charged pursuit skill in reserve until the first flier is close to the post."""
        if (not self.layout or not self.enabled or len(bars) != 1 or not isinstance(bars[0], EnemyBar)
                or bars[0].y >= 300 or not 1 <= bars[0].h <= 5 or math.dist(fix.position, self.anchor) > 2.2
                or getattr(ui, '_control_rotation_runner', None) is not None or ui.is_combo()):
            return False
        roster = getattr(ui, '_control_members', None)
        slot = getattr(ui, '_control_slot', None)
        if not isinstance(roster, dict) or slot not in roster or getattr(ui, '_control_slot_read', None) != slot:
            return False
        profile = roster[slot].profile
        return (profile.skill_followup and profile.skill_charges >= 2 and not profile.is_support
                and ui.is_hp_bar() and FIELD_SWITCH_HP < ui.hp_ratio() <= 1.
                and ui.control_detect_telegraph() == 'none')

    def distant_opening(self, ui, previous, now, fix, bars):
        """Stay at the post while the first distant flier is still moving in."""
        if self.started is None:
            self.started = now
        # 19:57:34: the single bar was only three pixels high at
        # y=248. A skill from 1.14 m carried us out to 5.05 and
        # 6.74 m in the next two observations, leaving the post exposed.
        if (not self.layout or not self.enabled or not 0. <= now - self.started <= 2.
                or not previous or not .1 <= now - previous[0] <= 1.5
                or len(bars) != 1 or not isinstance(bars[0], EnemyBar)
                or not ENEMY_TOP_BAR_Y < bars[0].y < 300 or not 1 <= bars[0].h <= FAR_BAR_HEIGHT
                or not (fix.similarity >= .9 and fix.inlier >= .55)
                or math.dist(fix.position, self.anchor) > 1.6 or math.dist(previous[1], fix.position) > .3):
            return False
        return (getattr(ui, '_control_rotation_runner', None) is None and not ui.is_combo()
                and ui.is_hp_bar() and FIELD_SWITCH_HP < ui.hp_ratio() <= 1.
                and ui.control_detect_telegraph() == 'none')

    def record(self, now, action):
        if self.enabled:
            # A follow-up and a light tap can both arrive during one
            # displacement. They should not erase it from the return check.
            if action in ('switch', 'skill'):
                self.last_motion = now, action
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
        crossing = (self.layout and action in ('skill', 'followup', 'attack', 'hold')
                    and fix.similarity >= .90 and fix.inlier >= .55
                    and _passed_centre(previous[1], fix.position, self.anchor, self.radius))
        if self.after_skill and not crossing:
            # 20395 08:14:26: skill then switch at 3.4 m, followed by
            # three returns. 20351 08:17:45: two skills at 3.0 m.
            # Limit only the next decision at the same measured stance.
            if not (action == 'skill' and .3 <= now - stamp <= .85 and len(bars) == 1
                    and fix.similarity >= .9 and fix.inlier >= .5
                    and min(before, gap) >= .7 * self.radius and abs(gap - before) <= .2
                    and math.dist(previous[1], fix.position) <= .35
                    and math.dist(previous[1], self.after_skill) <= .35
                    and math.dist(fix.position, self.after_skill) <= .35):
                return False
        elif not crossing and not (self.sequence and (outward or chain or edge)):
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
