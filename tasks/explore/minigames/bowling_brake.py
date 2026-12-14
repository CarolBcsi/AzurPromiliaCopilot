"""Shorten the PL20203 final walking command on the measured north approach."""
import math

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec

NORTH = (393.34, 293.16)
WEST = (393.23, 290.48)
SIGN = (393.838, 289.987, 202.298)
ANIMAL = (393.342, 288.478, 202.298)


def _strip(ui, walk, a, b):
    """Include the original stopping point and require a reversible, dry approach."""
    for p in (a, *_samples(a, b, .15)):
        y = _floor(walk.mesh, p)
        if (y is None or not abs(y-SIGN[2]) <= .15 or ui.nav_gate_at(101000, p)
                or math.dist(p, SIGN[:2]) < .65 or math.dist(p, ANIMAL[:2]) < 1.2):
            return False
    for start, end in ((a, b), (b, a)):
        if not ui.nav_flight_clear_of_gates(101000, start, end):
            return False
        line = walk.line(start, end)
        if line.is_blocked or line.water or line.steep:
            return False
        plan = walk.mesh.route(start, end, heights=(SIGN[2], SIGN[2]), radius=.1)
        if plan.status != 'mesh' or plan.points != [end] or hasattr(plan.points[0], 'kind'):
            return False
    return True


def brake_point(ui, spec, walk, here, stand):
    """Change distance only. Never authorize a corrective step or a tap after coasting."""
    if (game_lang() != 'cn' or spec.id != 20203 or stand != WEST or math.dist(here, NORTH) > .25):
        return stand
    if spec != minigame_spec(20203):
        return None
    for tag, spawner, point in (('npc', 6040898, SIGN), ('qb', 1452, ANIMAL)):
        rows = spec.objects_by_tag(tag)
        if len(rows) != 1 or rows[0].spawner != spawner or spec.object_world_pos(rows[0]) != point:
            return None
    # 00:11:32. The controller released at z=291.3 and coasted to
    # 289.8. The subsequent reversal passed the sign again. Request
    # braking earlier along this same straight line, before the reversal.
    gap = math.dist(here, stand)
    if not 2.4 <= gap <= 3.:
        return None
    goal = tuple(round(b + (a-b)*.7/gap, 3) for a, b in zip(here, stand))
    if (not _strip(ui, walk, here, goal) or not _strip(ui, walk, goal, stand)
            or not ui.is_in_main() or ui.is_mounted() or ui.is_flying() or ui._mg_is_challenge_hud()
            or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
            or enemy_bars(ui.device.image) or _protected(ui) or _close_plate(ui.device.image)):
        return None
    return goal
