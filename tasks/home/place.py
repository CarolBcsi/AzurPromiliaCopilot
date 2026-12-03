"""
Where the homestead puts what APC builds, on any homestead: spots over the buildable areas of the game data, the
nearest to the spawn first, each tried with the ghost of the game; the spots found full are remembered per config.

- The areas (可建造区域, home_block of plane 701001, blockType 0): per group the area of the highest expansion level
  the homestead has. 1号建筑区 and 2号建筑区 (40x25 m south and north of the path east of the spawn) become their
  2阶扩建 (59x39 m) at 家园扩建等级 2, after 家园扩建·一.
- The spots: each area cut evenly into cells of about PLACE_PITCH metres, which hold the largest footprint APC places
  (夏露露风宿舍 7x7, 锻造铺 6x8); a footprint that fits a quarter of a cell (a field 2x2, most buildings 2x4) is tried
  at the quarters, so small buildings stand side by side. Ordered by the walk from the spawn on the walk grid.
- The test: the ghost of a building lights ✓ where it fits (BUILD_CONFIRM), the status line reads 建筑重合 /
  离开建设区域 / 超出放置区域 where it does not; the ghost of a field lights the hoe (FIELD_HOE_ON).
- The memory, config/<config>.home_place.json: the spots found full with the smallest footprint that did not fit
  there, skipped by later runs for that footprint and larger ones. It is forgotten when the counts of the hub are not
  the ones the last run left (a field removed or added by hand, a new home level, an expansion); the fields APC made
  are counted in.
"""
from typing import NamedTuple

import numpy as np

from alasio.logger import logger

from module.config.config_file import ConfigFile
from tasks.map.route.planner import walk_costs


class PlaceArea(NamedTuple):
    id: int
    # Areas of one group replace each other as the homestead expands
    group: int
    # 家园扩建等级 that opens it
    level: int
    # World (x, z) of two opposite corners
    start: tuple
    end: tuple


# Stand-in for the HomeBlock keyword (asked of mapdata 2026-12-03): the building areas of home_block, blockType 0.
# 103 and 104 need unlockCondi 11009|2, 家园扩建等级 2
HOME_AREAS = (
    PlaceArea(101, 1, 1, (-64, -30), (-24, -5)),
    PlaceArea(102, 2, 1, (-64, 5), (-24, 30)),
    PlaceArea(103, 2, 2, (-64, 5), (-5, 44)),
    PlaceArea(104, 1, 2, (-64, -44), (-5, -5)),
)
# Stand-in for HomeBuilding.size (asked of mapdata 2026-12-03): home_object.homeItemSize of home_building.objId of the
# first level, metres on the grid, of the buildings HomeConstruct crafts
BUILDING_SIZES = {
    1000: (3, 4), 2004: (2, 4), 2007: (3, 4), 2008: (2, 4), 2014: (2, 4), 2021: (6, 8), 3023: (2, 4), 5001: (7, 7),
    8001: (3, 3), 10001: (2, 4), 13010: (2, 2), 13011: (6, 5),
}
# A field, 旱田 2016 and 良田 2033
FIELD_SIZE = (2, 2)
PLACE_PITCH = 8


def footprint(size):
    """
    Returns:
        tuple[int, int]: (short side, long side), a building may stand turned on the grid
    """
    return tuple(sorted(int(v) for v in size))


def footprint_low(sizes):
    """
    Returns:
        tuple[int, int]: The sides no footprint of `sizes` is smaller than, a spot full for it is full for each
    """
    sizes = [footprint(s) for s in sizes]
    return min(s[0] for s in sizes), min(s[1] for s in sizes)


def footprint_high(sizes):
    """
    Returns:
        tuple[int, int]: The sides no footprint of `sizes` is larger than, a spot where one did not fit is full for it
    """
    sizes = [footprint(s) for s in sizes]
    return max(s[0] for s in sizes), max(s[1] for s in sizes)


def place_areas(expansion, areas=HOME_AREAS):
    """
    Args:
        expansion (int): 家园扩建等级 of the homestead, 1 before 家园扩建·一
        areas (tuple[PlaceArea]):

    Returns:
        list[PlaceArea]: Per group the area of the highest level opened, by group
    """
    out = {}
    for area in areas:
        if area.level > expansion:
            continue
        if area.group not in out or area.level > out[area.group].level:
            out[area.group] = area
    return [out[group] for group in sorted(out)]


def place_cells(area, pitch=PLACE_PITCH):
    """
    Returns:
        list[tuple[float, float, float, float]]: (x1, z1, x2, z2) of the cells, the area cut evenly into cells of at
            least `pitch` metres
    """
    (ax1, az1), (ax2, az2) = area.start, area.end
    x1, x2 = sorted((ax1, ax2))
    z1, z2 = sorted((az1, az2))
    nx = max(int((x2 - x1) // pitch), 1)
    nz = max(int((z2 - z1) // pitch), 1)
    wx, wz = (x2 - x1) / nx, (z2 - z1) / nz
    return [(x1 + wx * i, z1 + wz * j, x1 + wx * (i + 1), z1 + wz * (j + 1)) for i in range(nx) for j in range(nz)]


def place_spots(areas, size, pitch=PLACE_PITCH):
    """
    Args:
        areas (list[PlaceArea]):
        size (tuple[int, int]): Footprint to place
        pitch (int):

    Returns:
        list[tuple[float, float]]: Where to try it: the middle of each cell, or of each quarter of a cell if it fits a
            quarter; the spots where it would stick out of the area are left out
    """
    short, long = footprint(size)
    out = []
    for area in areas:
        for x1, z1, x2, z2 in place_cells(area, pitch):
            wx, wz = x2 - x1, z2 - z1
            if long <= min(wx, wz) / 2:
                parts = [(x1 + wx * (i + .5) / 2, z1 + wz * (j + .5) / 2) for i in range(2) for j in range(2)]
            else:
                parts = [((x1 + x2) / 2, (z1 + z2) / 2)]
            out += [(round(x, 1), round(z, 1)) for x, z in parts if area_holds(area, (x, z), (short, long))]
    return out


def area_holds(area, spot, size):
    """
    Returns:
        bool: If a footprint centred on the spot stays in the area, either way round
    """
    (ax1, az1), (ax2, az2) = area.start, area.end
    x1, x2 = sorted((ax1, ax2))
    z1, z2 = sorted((az1, az2))
    half = max(size) / 2
    return x1 + half <= spot[0] <= x2 - half and z1 + half <= spot[1] <= z2 - half


def place_order(spots, start, walk=None):
    """
    Args:
        spots (list[tuple[float, float]]):
        start (tuple[float, float]): Where the walks start, the spawn of the scene
        walk (WalkGrid): Walk grid of the plane, None for straight lines

    Returns:
        list[tuple[float, float]]: The spots, the shortest walk from `start` first
    """
    if not spots:
        return []
    costs = walk_costs(walk, [start] * len(spots), spots)
    return [spots[i] for i in np.argsort(costs, kind='stable')]


def spot_key(spot):
    return f'{spot[0]:g},{spot[1]:g}'


class PlaceMemory:
    """
    What the placements of a config found, config/<config>.home_place.json:

        {"version": 1,
         "key": [home level, 家园扩建等级, 未开垦 of the hub],
         "full": {"-59.8,-9.9": [[2, 2]], ...},     # spot -> footprints (short, long) that did not fit there
         "waiting": 2,                              # buildings crafted at the 工作台 still to place
         "crafted": [8001, 13010],                  # HomeBuilding ids of them, for their footprints
         "ready": 1764756000}                       # when the 工作台 is done with them, epoch seconds
    """

    def __init__(self, config, folder=None):
        """
        Args:
            config (Config | str):
            folder (str): Where the configs are, see ConfigFile; the template config keeps nothing
        """
        self.file = ConfigFile(config, 'home_place', folder=folder)
        self.saved = folder is not None or not getattr(config, 'is_template_config', False)
        data = self.file.load() if self.saved and self.file.exists() else {}
        self.key = data.get('key')
        self.full = {k: [tuple(f) for f in v] for k, v in data.get('full', {}).items()}
        self.waiting = int(data.get('waiting', 0))
        self.crafted = [int(b) for b in data.get('crafted', [])]
        self.ready = float(data.get('ready', 0))

    def check(self, key):
        """
        Forget the full spots if the counts of the hub are not the ones the last run left.

        Args:
            key (list): [home level, 家园扩建等级, 未开垦 of the hub]
        """
        key = list(key)
        if self.key == key:
            return
        if self.full:
            logger.info(f'Hub counts {key}, not {self.key}: forget {len(self.full)} full spots')
        self.full = {}
        self.key = key

    def is_full(self, spot, size):
        """
        Returns:
            bool: If a footprint as small as `size` or smaller did not fit at the spot
        """
        short, long = footprint(size)
        return any(a <= short and b <= long for a, b in self.full.get(spot_key(spot), ()))

    def mark(self, spot, size):
        """
        The footprint `size` did not fit at the spot, nor will any larger one.
        """
        size = footprint(size)
        if self.is_full(spot, size):
            return
        key = spot_key(spot)
        kept = [f for f in self.full.get(key, ()) if not (size[0] <= f[0] and size[1] <= f[1])]
        self.full[key] = kept + [size]

    def taken(self, spot):
        """
        Something was put on the spot, nothing fits there any more.
        """
        self.mark(spot, FIELD_SIZE)

    def sizes(self):
        """
        Returns:
            list[tuple[int, int]]: Footprints of the buildings waiting, the largest of the crafted ones if unknown
        """
        sizes = [BUILDING_SIZES[b] for b in self.crafted if b in BUILDING_SIZES]
        return sizes or [footprint_high(BUILDING_SIZES.values())]

    def save(self, key=None):
        """
        Args:
            key (list): The counts the hub will show when nothing else changed, see check()
        """
        if key is not None:
            self.key = list(key)
        if self.waiting <= 0:
            self.waiting, self.crafted, self.ready = 0, [], 0
        if not self.saved:
            return
        self.file.save({
            'key': self.key,
            'full': {k: [list(f) for f in v] for k, v in self.full.items()},
            'waiting': self.waiting,
            'crafted': self.crafted,
            'ready': int(self.ready),
        })
