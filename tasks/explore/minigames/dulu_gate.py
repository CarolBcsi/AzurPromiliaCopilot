"""Use the same northern gap across successive observations of PL12054's second Dulu."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames import dulu
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.dulu_flank import FIRST, PEN, SECOND, THIRD, layout
from tasks.explore.minigames.herd_route import _dry_lane

POSTS = ((-.016, -490.219), (1.939, -487.062))


def north_pen(ui, spawn, pen, reference, props):
    spec = minigame_spec(12054)
    if (game_lang() != 'cn' or spawn != SECOND or pen != PEN or reference != THIRD or not layout(spec, FIRST, pen)
            or not ui._has_nav_context() or ui.minimap.plane != spec.plane or not all(p in props for p in POSTS)
            or [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)] != list(props)):
        return None
    return spec


def _bends(animal, props):
    # The nearest short offset switched sides at 14:43:26 and 14:43:36
    # as the measured animal shifted .24 m. Aim through the 3.71 m gap
    # instead. The perpendicular foot is a bend, never a delivery point.
    west, north = POSTS
    width = math.dist(west, north)
    for offset in (0., -.05, .05, -.10, .10, -.125, .125, -.15, .15, -.175, .175):
        x, z = (a + (b - a) * (.5 + offset / width) for a, b in zip(west, north))
        dx, dz = x - animal[0], z - animal[1]
        span = dx * dx + dz * dz
        if span < 1.:
            continue
        t = ((PEN[0] - animal[0]) * dx + (PEN[1] - animal[1]) * dz) / span
        if t < 1.:
            continue
        bend = animal[0] + t * dx, animal[1] + t * dz
        if (math.dist(bend, PEN[:2]) <= 3.25 and dulu._flank_clearance(animal, bend, props) >= 1.65
                and dulu._flank_clearance(bend, PEN[:2], props) >= 1.65):
            yield bend


def north_aim(here, animal, props, ordinary):
    """Keep the original alignment limit. Prefer a clear push over a needless reversal."""
    if (not -10. <= animal[0] <= -.5 or not -486.5 <= animal[1] <= -480.
            or not 7. <= math.dist(animal, PEN[:2]) <= 18.
            or dulu._flank_clearance(animal, ordinary[:2], props) >= 1.65):
        return None
    first = None
    for bend in _bends(animal, props):
        if not dulu._lineup(here, animal, bend):
            return bend
        if first is None:
            first = bend
    return first


def safe_step(ui, spec, here, animal, aim, destination, props, *, circle):
    """Check all three ground segments. No sideways move inside the flight zone."""
    from tasks.explore.minigames.escort import _herd_count

    image = ui.device.image
    if (not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1. or ui.is_field_locked_on()
            or ui.joystick.is_down or _saddle_colour(image) != 'white' or _herd_count(ui, 3) != 1
            or (circle and dulu._flank_clearance(here, destination, [animal]) < 6.75)
            or dulu._flank_clearance(here, destination, props) < 1.65
            or dulu._flank_clearance(here, destination, [THIRD[:2]]) < 6.75):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    for start, end in ((here, destination), (animal, aim), (aim, PEN[:2])):
        if (not _dry_lane(ui, walk, start, end)
                or any(ui.nav_gate_at(spec.plane, p) for p in (start, *_samples(start, end, .5)))):
            return False
    heights = _floor(mesh, here), _floor(mesh, destination)
    plan = walk.plan(here, destination, radius=.6, heights=heights)
    return plan.status in ('straight', 'mesh') and plan.points == [destination]
