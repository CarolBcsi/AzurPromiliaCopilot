"""
Ways that end at a distance: a kibo is walked up to until a card reaches it, one that attacks is not to notice her.

`Waypoint.threshold` tells where the way ends, it says nothing of the way before: its corners are walked to within 3 m,
and a flight comes down on the waypoint itself, its landing is reckoned to there. With `Waypoint.keep_off` a leg that
leads nearer ends at that distance, the corners behind it are left out, and a flight goes to ground before it.
"""
import math
from dataclasses import replace

from alasio.logger import logger

from tasks.map.resource.resource import bearing, distance

# Degrees off the straight way, seen from the place she keeps off: the first with ground for a landing is taken
LANDING_TURNS = (0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180)
# A landing is a few metres off: flat ground so far around it if there is any, in metres of height so flat
LANDING_ROOM = 4.
LANDING_FLAT = 3.
# No flight over fewer metres
LANDING_LEAST = 5.
# Metres a mount slides on
RIDE_SLIDE = 4.


class KeepOffMixin:
    # Of the way she is on, see goto()
    nav_keep_off = None

    def keep_off_leg(self, waypoint, end):
        """
        Args:
            waypoint (Waypoint): The next point of a way on the ground
            end (bool): If she stops there

        Returns:
            tuple[Waypoint | None, bool]: Where this leg ends and if she stops there. None if she is as near as she may
                come already, this point counts as reached then
        """
        keep, here = self.nav_keep_off, self.minimap.position
        if keep is None or here is None:
            return waypoint, end
        way = distance(here, waypoint.position)
        go = way - waypoint.get_threshold(end)
        if go <= 0:
            return waypoint, end
        spot = tuple(waypoint.position)[:2]
        leg = [tuple(a + (b - a) * k / 100 * go / way for a, b in zip(here, spot)) for k in range(101)]
        off = [distance(point, keep.position) for point in leg]
        if min(off) >= min(keep.metres, off[0]) - .5:
            # Not nearer than allowed, or away from it
            return waypoint, end
        metres = keep.metres + (RIDE_SLIDE if self.nav_riding else 0.)
        stop = next(k for k, m in enumerate(off) if m <= metres + .5)
        if stop == 0:
            logger.info(f'Goto {waypoint}: {off[0]:.0f}m off, not nearer')
            return None, end
        logger.info(f'Goto {waypoint}: leads to {min(off):.0f}m off, ends at {metres:.0f}m')
        return replace(waypoint, position=leg[stop], threshold=3. if self.nav_riding else 1., speed='run'), True

    def keep_off_landing(self, waypoint):
        """
        Args:
            waypoint (Waypoint): Of a flight

        Returns:
            Waypoint | None: Where the flight comes down, `waypoint` itself if that is far enough. None if she does not
                fly: she is as near already, or there is no ground to land on
        """
        keep, here = self.nav_keep_off, self.minimap.position
        if keep is None or distance(waypoint.position, keep.position) >= keep.landing - .5:
            return waypoint
        if here is None:
            return waypoint if keep.or_land else None
        level = self.nav_height_here(here)
        same = None in (level, waypoint.height) or abs(level - waypoint.height) <= LANDING_FLAT
        if same and distance(here, keep.position) <= keep.landing + LANDING_LEAST:
            logger.info(f'Goto {waypoint}: {distance(here, keep.position):.0f}m off, no flight')
            return None
        straight = bearing(keep.position, here)
        walk = self.nav_walk()
        mesh = getattr(walk, 'mesh', None) if walk is not None else None
        for flat in (True, False):
            for turn in LANDING_TURNS:
                angle = math.radians(straight + turn)
                spot = (keep.position[0] + keep.landing * math.sin(angle),
                        keep.position[1] + keep.landing * math.cos(angle))
                found, height = self.keep_off_ground(mesh, spot, waypoint.height, keep.landing, flat)
                if found and not (same and distance(here, spot) < LANDING_LEAST):
                    logger.info(f'Goto {waypoint}: the flight ends {keep.landing:.0f}m before it, '
                                f'at ({spot[0]:.1f}, {spot[1]:.1f})')
                    return replace(waypoint, position=spot, threshold=3., height=height)
        logger.info(f'Goto {waypoint}: no ground to land on {keep.landing:.0f}m before it')
        return waypoint if keep.or_land else None

    def keep_off_ground(self, mesh, spot, height, metres, flat):
        """
        Args:
            mesh (NavMesh | None): Of the walk grid, None if the map has none
            spot (tuple[float, float]):
            height (float | None): Of the ground at the end of the way, None if not known
            metres (float): To there
            flat (bool): Only with room for a landing beside it

        Returns:
            tuple[bool, float | None]: If a flight can come down there, and its height if known
        """
        if mesh is None:
            return True, height

        def level(point, near):
            heights = [float(mesh.height(tri, point)) for tri in mesh.candidates(point, radius=.5)
                       if mesh.contains(tri, point)]
            if not heights:
                return None
            return max(heights) if near is None else min(heights, key=lambda y: abs(y - near))

        ground = level(spot, height)
        if ground is None or height is not None and abs(ground - height) > max(4., metres * .4):
            return False, None
        if self.nav_has_roof_above(self.minimap.plane, spot, ground):
            return False, None
        if flat:
            for x, z in ((LANDING_ROOM, 0.), (-LANDING_ROOM, 0.), (0., LANDING_ROOM), (0., -LANDING_ROOM)):
                beside = level((spot[0] + x, spot[1] + z), ground)
                if beside is None or abs(beside - ground) > LANDING_FLAT:
                    return False, None
        return True, ground
