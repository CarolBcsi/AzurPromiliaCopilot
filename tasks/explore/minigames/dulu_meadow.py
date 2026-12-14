"""Recheck the first PL20111 Dulu against the untouched western marker and the pen entrance."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.herd_route import _dry_lane

FIRST = (871.15, 1297.62, 171.626)
WEST = (822.95, 1309.41, 172.31)
NORTH = (867.42, 1322.54, 172.268)
PEN = (848.723, 1302.983, 173.086)


def first_meadow(spec, spawn, pen, props):
    """The second and third animals can only be references on the first drive."""
    if (game_lang() != 'cn' or spec.id != 20111 or spec != minigame_spec(20111)
            or spec.plane != 101000 or spec.type != 26 or spawn != FIRST or pen != PEN):
        return False
    herd = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    return (sorted(herd) == sorted((FIRST, WEST, NORTH))
            and [spec.object_world_pos(o) for o in spec.objects_by_tag('trigger')] == [PEN]
            and [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)] == list(props))


def western_pair(markers, fix):
    """Keep only an unambiguous near marker and its single 36–60 m reference."""
    from tasks.explore.minigames.dulu import _reference_camera

    here = fix.position
    if (not fix.local or fix.plane != 101000 or here is None or not all(map(math.isfinite, here))
            or not (fix.similarity >= .68 and fix.inlier >= .42)
            or not 855. <= here[0] <= 884. or not 1289. <= here[1] <= 1301.):
        return None
    west, north = math.dist(here, WEST[:2]), math.dist(here, NORTH[:2])
    if not 35. <= west <= 62. or west - north < 6. or north < 20.:
        return None
    near = [m for m in markers if 2 <= m.distance <= 15]
    far = [m for m in markers if abs(m.distance - west) <= 1.25]
    if len(near) != 1 or len(far) != 1 or len(markers) not in (2, 3):
        return None
    if len(markers) == 3:
        # The third animal is sometimes visible above the far side of the
        # pen. A second plausible western range makes the pair unusable.
        extra = [m for m in markers if m not in (near[0], far[0])]
        if len(extra) != 1 or abs(extra[0].distance - north) > 1.25:
            return None
    # 08:30:45: the same 59 m and 9 m icons did not move while the
    # measured cone alternated between 284.5 and 241.4 degrees.
    return _reference_camera([near[0], far[0]], here, WEST)


def clear_entry(ui, spec, here, animal, aim, props):
    """Veto an obstructed final push. No path, heading or movement can be inferred from this check."""
    from tasks.explore.minigames.dulu import _flank_clearance

    if math.dist(animal, PEN[:2]) > 8.:
        return True
    # 11:17:17: the previous bias avoided the two boxes but crossed
    # within .14 m of Guagua and his stool. The Dulu turned 48 degrees
    # away from the intended push. The sign also blocks the west side.
    fixtures = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6041161, 171058, 6040808)]
    if (len(fixtures) != 3 or math.dist(aim[:2], PEN[:2]) > 2.
            or _flank_clearance(animal, aim[:2], [*props, *fixtures]) < 1.65):
        return False
    walk = ui.nav_walk(spec.plane)
    if not walk or walk.mesh is None or walk.mesh.tags is None or walk.mesh.vertex_y is None:
        return False
    return (_dry_lane(ui, walk, here, animal) and _dry_lane(ui, walk, animal, aim[:2]))


def would_scatter(here, animal, destination):
    """An arc is only an observation move if the chord stays outside the flight zone."""
    from tasks.explore.minigames.dulu import _flank_clearance

    return _flank_clearance(here, destination, [animal]) < 6.75
