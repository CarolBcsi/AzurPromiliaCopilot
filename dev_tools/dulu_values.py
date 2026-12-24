"""
Work out the plans of 嘟噜回巢: how many seconds it takes to have a Dulu in the pen, for every place of the Dulu and
of the player round it, into `assets/explore/dulu/<id>.npz`. What they are for: `tasks/explore/minigames/dulu_plan.py`.

Made from, and to be made again when one of these changes (the key in a file is their hash, a file that does not fit is
not used):
- `tasks/explore/minigames/dulu_pens.py`: fences, radius and cone of the pens, from the client's playable_<id>.asset
- `assets/map/<plane>/navmesh.npz` within 40 m of the pen (dev_tools.map_extract)
- `assets/map/minigames.json` and `assets/map/<plane>/objects.json`: the pen, Guagua, trees and ores round it
- the rules and the raster at the top of dulu_plan.py and dulu_field.py

3 to 9 minutes and up to 4.5 GB of memory for a pen: not on the machine the game is played from.

Run:
    .venv/bin/python -m dev_tools.dulu_values [ID ...]
"""
import argparse
import math
import time

import numpy as np

from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.dulu_field import Ground
from tasks.explore.minigames.dulu_herd import posts
from tasks.explore.minigames.dulu_pens import PENS
from tasks.explore.minigames.dulu_plan import (
    FOLDER,
    LAYERS,
    LOST,
    NEVER,
    ONE,
    REACH,
    RUN_SPEED,
    SIDES,
    Drive,
    key,
    save,
)
from tasks.map.route.walk import load_walk

# Directions she may go in, degrees from the one at the Dulu
TURNS = np.array([0., 30., -30., 60., -60., 90., -90., 135., -135.])
# Metres of way to the pen the values reach beyond the first places of the Dulu
FURTHER = 12.
# Metres of way taken together, how often all of them at most, and seconds that still count as a change
BAND, SWEEPS, CHANGE = 1.5, 60, .1


def stands(ground):
    """
    Where she can be round every place of a Dulu. Values are only read from there: in front of the pen of 20112 the
    ground ends 6 m behind the Dulu, the far side counted 22 s for a push of 2 s and she left it standing there.

    Returns:
        np.ndarray: (layers, sides, n * n)
    """
    points = np.stack([ground.x.ravel(), ground.z.ravel()], -1) + ground.centre
    sides = np.arange(SIDES) * 2 * math.pi / SIDES
    return np.stack([[ground.is_free(points + apart * np.array([math.sin(a), math.cos(a)])) for a in sides]
                     for apart in LAYERS])


def steps(drive, cells, index, ok):
    """
    Every step of ONE seconds: from each layer and side, in each direction, with each cone, for each Dulu.

    Args:
        drive: Drive without values
        cells: (n,) places of a Dulu
        index: (all cells,) their number, n for free ground that is too far off
        ok: (layers, sides, n + 1) whether she can stand there

    Returns:
        tuple: (4, layers, sides, directions, cones, n) the states round where it leads to, their shares, and without
            the 4 the seconds spent
    """
    ground, n = drive.ground, len(cells)
    dulu = np.stack([ground.x.ravel()[cells], ground.z.ravel()[cells]], 1) + ground.centre
    parts = len(TURNS), len(drive.cone), n
    shape = len(LAYERS), SIDES, *parts
    to, share = np.zeros((4, *shape), np.int32), np.zeros((4, *shape), np.float32)
    spent = np.zeros(shape, np.float32)
    turns, cone = (v.ravel() for v in np.meshgrid(np.radians(TURNS), drive.cone, indexing='ij'))
    many = len(turns)
    own = np.tile(np.arange(n), many)
    birds, turns, aside = np.tile(dulu, (many, 1)), np.repeat(turns, n), np.repeat(cone, n)
    for side in range(SIDES):
        a = side * 2 * math.pi / SIDES
        run = -np.stack([np.sin(a + turns), np.cos(a + turns)], 1)
        for layer, apart in enumerate(LAYERS):
            here = birds + apart * np.array([math.sin(a), math.cos(a)])
            players, moved, inside = drive._step(here, run, birds, aside)
            j, i = ground.cell(moved)
            cell = index[j * ground.n + i]
            cell = np.where(cell < 0, own, cell)
            around, weight = drive._round(players - moved)
            states = around * (n + 1) + cell
            weight = weight * ok.ravel()[states] * drive._reached(players, moved, around)
            total = weight.sum(0)
            late = np.maximum(np.hypot(*(players - moved).T) - LAYERS[-1], 0.) / RUN_SPEED
            goes_on = np.isinf(inside) & (total > .05)
            seconds = np.where(np.isfinite(inside), inside, np.where(goes_on, ONE + late, NEVER))
            weight = np.where(goes_on, weight / np.maximum(total, .05), 0.)
            spent[layer, side] = seconds.reshape(parts)
            to[:, layer, side], share[:, layer, side] = states.reshape(4, *parts), weight.reshape(4, *parts)
    return to, share, spent


def solve(ground, radius, cone, far):
    """
    Value iteration: she always takes the direction after which least is left.

    Args:
        ground: Ground round the pen
        radius: Radius of the pen
        cone: Degrees of the cone a Dulu flees in
        far: Metres of way to the pen the values reach

    Returns:
        tuple: (layers, sides, n, n) seconds, sweeps it took
    """
    drive = Drive(ground, radius, cone)
    way, off = drive.way.ravel(), np.hypot(ground.x, ground.z).ravel()
    cells = np.flatnonzero(ground.free.ravel() & (way < far) & (off <= REACH))
    # From the pen outwards, a push leads to a place nearer to it
    cells = cells[np.argsort(way[cells], kind='stable')]
    n = len(cells)
    index = np.where(ground.free, n, -1).ravel()
    index[cells] = np.arange(n)
    ok = np.concatenate([stands(ground)[..., cells], np.ones((len(LAYERS), SIDES, 1), bool)], 2)
    to, share, spent = steps(drive, cells, ground.grown(index), ok)
    value = np.full(ok.shape, NEVER, np.float32)
    value[..., :n][..., off[cells] <= radius] = 0.
    value[..., n] = LOST
    bands = np.unique([*np.searchsorted(way[cells], np.arange(0., far + BAND, BAND)), n])
    flat = value.ravel()
    for sweep in range(1, SWEEPS + 1):
        change = 0.
        for low, high in zip(bands, bands[1:]):
            part = np.s_[..., low:high]
            before = value[part].copy()
            for _ in range(3):
                cost = ((flat[to[part]] * share[part]).sum(0) + spent[part]).mean(-2).min(-2)
                value[part] = np.minimum(value[part], np.where(ok[part], cost, NEVER))
            change = max(change, float((before - value[part]).max(initial=0.)))
        if change < CHANGE:
            break
    result = np.full((len(LAYERS), SIDES, ground.free.size), NEVER, np.float32)
    result[..., cells] = value[..., :n]
    return result.reshape(len(LAYERS), SIDES, *ground.free.shape), sweep


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('ids', nargs='*', type=int, default=sorted(PENS))
    parser.add_argument('--folder', default=FOLDER)
    args = parser.parse_args()
    for plid in args.ids or sorted(PENS):
        spec, started = minigame_spec(plid), time.monotonic()
        pen = spec.object_world_pos(spec.objects_by_tag('trigger')[0])
        cone, radius, rails = PENS[plid]
        mesh = load_walk(spec.plane).mesh
        ground = Ground(pen, [*rails, *posts(spec, pen)], mesh)
        way = ground.at(ground.to_pen(radius), [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('qibo')])
        value, sweeps = solve(ground, radius, cone, float(max(way)) + FURTHER)
        save(plid, key(pen, cone, radius, ground.rails, mesh), value, args.folder)
        print(f'{plid}: {sweeps} sweeps, {time.monotonic() - started:.0f} s', flush=True)


if __name__ == '__main__':
    main()
