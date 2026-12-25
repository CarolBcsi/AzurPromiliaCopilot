"""
T02: where she is by the marker of a seed alone. Over some places the minimap finds nothing: a plain roof, a bright sky
behind it, the edge of the map drawn over it. The marker is always there, in the view or on its edge, with the range.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tasks.explore.minigames.race_look import FEET, marker_place

# Directions to the seed that are tried, degrees off the view and over the level, and once more round the best
COARSE = np.arange(-180., 180., 4.), np.arange(-85., 86., 5.)
FINE = np.arange(-4., 4.1, 1.), np.arange(-5., 5.1, 1.)
# How well the marker fits a direction, in half axes of MARKER_EDGE
FITS = .1
# The middle of the whole metres that are printed
RANGE = .5
# A place is not better known than this by a marker, metres, and that part of the range: the view reads 5 degrees off
ROUGH = 1.
TURNED = .08


@dataclass(frozen=True)
class Whereabouts:
    place: tuple[float, float]
    height: float
    # How far off that can be, metres
    off: float
    # How badly it fits the marker and what was known before, in squares of the usual error
    cost: float


def place_by_marker(marker, seed, camera, there, off, chance):
    """
    A marker in the view gives the direction to its seed, and with the range the place. One on the edge gives a line of
    places: the one nearest to where the model has her.

    Args:
        marker (Marker): With its range
        seed: (x, z, height)
        camera: Yaw of the view, degrees. If that is off the place is turned round the seed by as much, and so is every
            push of the stick: she still gets there
        there: Where the model has her (x, z)
        off: How far off that can be, metres
        chance: How likely she is at each of these heights, 0 to 1

    Returns:
        Whereabouts:
    """
    aside, over = (a.ravel() for a in np.meshgrid(*COARSE))
    for grid in (FINE, None):
        x, z, height, cost = _costs(marker, seed, camera, there, off, chance, aside, over)
        k = int(cost.argmin())
        if grid is not None:
            weights = np.exp(-.5 * (cost - cost[k])) * np.cos(np.radians(over))
            spread = float(np.sqrt(np.average((x - x[k]) ** 2 + (z - z[k]) ** 2, weights=weights)))
            aside, over = (a.ravel() for a in np.meshgrid(grid[0] + aside[k], np.clip(grid[1] + over[k], -89., 89.)))
    return Whereabouts((float(x[k]), float(z[k])), float(height[k]), max(spread, ROUGH + TURNED * marker.metres),
                       float(cost[k]))


def _costs(marker, seed, camera, there, off, chance, aside, over):
    yaw, up = np.radians(camera + aside), np.radians(over)
    metres = marker.metres + RANGE
    level, rise = metres * np.cos(up), metres * np.sin(up) - FEET
    x, z = seed[0] - level * np.sin(yaw), seed[1] - level * np.cos(yaw)
    height = seed[2] - rise
    u, v = marker_place((x, z), seed, rise, camera)
    drawn = ((u - marker.place[0]) ** 2 + (v - marker.place[1]) ** 2) / FITS ** 2
    known = ((x - there[0]) ** 2 + (z - there[1]) ** 2) / off ** 2
    return x, z, height, drawn + known - 2. * np.log(np.maximum(chance(height), 1e-9))
