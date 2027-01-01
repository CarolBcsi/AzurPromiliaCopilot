"""
The ground round a special kibo by the game's navigation mesh: 27-01-01 a 星彩火烈鹰 flew over the nest on a rock
pillar, 13 x 20 m on top and 20 to 55 m high. She stood on it seven times and walked off its edge five times, each way
back up took one to four minutes.
"""
import math

import numpy as np

from tasks.map.route.navmesh import WATER_TAG

# Metres between the points that are looked at
CELL = 1.5
# Ground this much lower or higher at the next point is another one: no step but a wall or an edge
STEP = 2.
# A walk that ends this much below her ground is a fall, metres
FALL = 6.
# As far from an edge as a landing ends beside its goal (0.5 to 3.3 m, 14 of them)
EDGE = 3.


def ground_heights(mesh, point, radius=0.):
    """
    Args:
        mesh (NavMesh):
        point (tuple[float, float]): World (x, z)
        radius (float): Metres, 0 for the ground right there

    Returns:
        list[float]: Height of each layer. Of one beside the point where it is nearest: the plane of a steep triangle
            goes on far above or below its ground
    """
    heights = []
    for t in mesh.candidates(point, radius=radius or .1):
        if mesh.contains(t, point):
            heights.append(float(mesh.height(t, point)))
        elif radius and (edge := mesh._nearest_point(t, point)) and math.dist(edge, point) <= radius:
            heights.append(float(mesh.height(t, edge)))
    return heights


def ground_known(mesh, here, known=None):
    """
    Args:
        known (float | None): Her height as the walk knows it. A flight that missed the top leaves that of its goal

    Returns:
        float | None: Of the ground she stands on, None if there are several and nothing tells which
    """
    heights = ground_heights(mesh, here) or ground_heights(mesh, here, radius=1.)
    if not heights:
        return None
    if max(heights) - min(heights) <= STEP:
        return heights[0]
    near = [y for y in heights if known is not None and abs(y - known) <= FALL]
    return min(near, key=lambda y: abs(y - known)) if near else None


def is_water(mesh, point, height, fit=STEP):
    """
    Returns:
        bool: If she swims there: the highest ground right at the point that fits the height is water
    """
    fits = [(y, mesh.tags[t] != WATER_TAG) for t in mesh.candidates(point, radius=.1)
            if mesh.contains(t, point) and abs((y := float(mesh.height(t, point))) - height) <= fit]
    return bool(fits) and not max(fits)[1]


def own_ground(mesh, here, height, reach):
    """
    Args:
        here (tuple[float, float]): Where she stands
        height (float): Of her ground
        reach (float): Metres to each side

    Returns:
        dict[tuple[float, float], float]: The points of a grid she walks to without a fall, and their heights
    """
    size = math.ceil(reach / CELL)
    found, todo = {(0, 0): height}, [(0, 0)]
    while todo:
        i, j = todo.pop()
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cell = i + di, j + dj
            if cell in found or max(map(abs, cell)) > size:
                continue
            heights = ground_heights(mesh, (here[0] + cell[0] * CELL, here[1] + cell[1] * CELL))
            y = min(heights, key=lambda h: abs(h - found[i, j]), default=None)
            if y is not None and abs(y - found[i, j]) <= STEP:
                found[cell] = y
                todo.append(cell)
    return {(here[0] + i * CELL, here[1] + j * CELL): y for (i, j), y in found.items()}


def is_fall(mesh, goal, height):
    """
    Returns:
        bool: If all ground at a goal is deep below `height`, or there is none
    """
    heights = ground_heights(mesh, goal, radius=1.) or ground_heights(mesh, goal, radius=EDGE)
    return not heights or max(heights) < height - FALL


def foothold(mesh, here, height, goal, off=None):
    """
    A goal on her own ground for one over its edge or in the water: no star-link opens there.

    Args:
        here (tuple[float, float]): Where she stands
        height (float): Of her ground
        goal (tuple[float, float]):
        off (tuple[float, float] | None): A place the goal leads away from: as far off it as her ground goes, at most as
            far as the goal is. None for the point next to the goal

    Returns:
        tuple[float, float]: The goal as it is if it is neither, or water and no land is near
    """
    fall = is_fall(mesh, goal, height)
    if not fall and not is_water(mesh, goal, height, fit=FALL):
        return goal
    ground = own_ground(mesh, here, height, math.dist(here, goal) + CELL)
    land = {point for point, y in ground.items() if not is_water(mesh, point, y)}

    def inside(points):
        return [(x, z) for x, z in points if all(
            (x + dx, z + dz) in points for dx, dz in ((CELL, 0), (-CELL, 0), (0, CELL), (0, -CELL)))]

    inner = inside(land)
    if not inner and not fall:
        return goal
    inner = inner or inside(ground) or [tuple(here)]
    if off is None:
        return min(inner, key=lambda p: math.dist(p, goal))
    wanted = math.dist(off, goal)
    return max(inner, key=lambda p: (round(min(math.dist(p, off), wanted)), -math.dist(p, here)))


def layer_goal(mesh, place, height, reach, fit):
    """
    Where to land on the ground a special kibo is over: its place as told from far below is up to 17 m wrong, and the
    ground at that height may be a small one.

    Args:
        place (tuple[float, float]): Of the kibo, about
        height (float): Of that ground
        reach (float): Metres from the place
        fit (float): So much higher or lower is the same ground

    Returns:
        tuple[float, float]: The place itself if that ground is all round it, else the nearest point EDGE inside, or
            the one farthest inside. On land if there is any. The place if there is no such ground
    """
    size = math.ceil(reach / CELL) + 2
    grid = np.arange(-size, size + 1) * CELL
    level = np.array([[any(abs(y - height) <= fit for y in ground_heights(mesh, (place[0] + dx, place[1] + dz)))
                       for dz in grid] for dx in grid])
    away = np.hypot(*np.meshgrid(grid, grid, indexing='ij'))
    land = level.copy()
    for i, j in np.argwhere(level):
        land[i, j] = not is_water(mesh, (place[0] + grid[i], place[1] + grid[j]), height, fit=fit)
    if (land & (away <= reach)).any():
        level = land
    points = np.argwhere(level & (away <= reach))
    if not len(points):
        return place
    edges = np.argwhere(~level)
    room = np.full(len(points), EDGE) if not len(edges) else np.minimum(
        np.sqrt(((points[:, None] - edges[None]) ** 2).sum(axis=2)).min(axis=1) * CELL, EDGE)
    if level[size, size] and room[(points == size).all(axis=1)][0] >= EDGE:
        return place
    i, j = points[np.lexsort((away[tuple(points.T)], -room.round(1)))[0]]
    return float(place[0] + grid[i]), float(place[1] + grid[j])
