"""
Golden tests of the generated map data: tasks/map/keywords and assets/map/<plane>/objects.json.

Known values are game-table values; the screen positions below were measured on private 1280x720 captures
(big map: adventure_map_01, the six area labels read by OCR; minimap: world_idle_01/02 matched against the
stitched texture at x=-92.7 z=-511.3).
"""
import json
import os
import random

import numpy as np
import pytest

from dev_tools.keyword_extract import ROOT
from tasks.map.keywords import MapLabel, MapMarkerType, MapPlace, MapPlane, MapRegion, MapZone, Teleport


def load_objects(plane):
    with open(os.path.join(ROOT, 'assets', 'map', str(plane), 'objects.json'), encoding='utf-8') as f:
        return json.load(f)


def test_counts():
    assert len(MapPlane.instances) == 19
    assert (len(MapRegion.instances), len(MapZone.instances), len(MapPlace.instances)) == (9, 33, 43)
    assert len(MapLabel.instances) == 44
    assert len([t for t in Teleport.instances.values() if not t.is_gate]) == 29
    assert len([t for t in Teleport.instances.values() if t.is_gate]) == 4
    assert len(MapMarkerType.instances) == 36


"""
Planes: world <-> texture
"""


def test_plane_round_trip():
    rng = random.Random(1)
    for plane in MapPlane.instances.values():
        for _ in range(50):
            x = plane.centre[0] + (rng.random() - 0.5) * plane.scene_size[0]
            z = plane.centre[1] + (rng.random() - 0.5) * plane.scene_size[1]
            u, v = plane.world_to_map(x, z)
            assert 0 <= u <= plane.texture_size[0] and 0 <= v <= plane.texture_size[1] or plane.rotation % 90
            back = plane.map_to_world(u, v)
            assert back == pytest.approx((x, z), abs=1e-6), plane


def test_plane_100000():
    plane = MapPlane.find('新芽山谷')
    assert plane.id == 100000 and plane.scene == 100
    # Decoded, stitched 8x8 tiles of 1024 px for 2100 m
    assert plane.texture_size == (8192, 8192) and plane.tiles == (8, 8, 1024)
    assert plane.px_per_m == pytest.approx(3.901, abs=1e-3)
    # The top-left corner is the north-west corner: x -1039, z 1006
    assert plane.world_to_map(-1039, 1006) == pytest.approx((0, 0))
    assert plane.world_to_map(11, -44) == pytest.approx((4096, 4096))
    # x east = texture right, z north = texture up
    u, v = plane.world_to_map(-92.7, -511.3)
    assert (u, v) == pytest.approx((946.3 * 8192 / 2100, 1517.3 * 8192 / 2100))
    assert plane.tile(u, v) == (5, 3)
    assert MapPlane.find('弗利斯城邦').px_per_m == pytest.approx(3.2768)
    # The big map opens at enterScale
    assert (plane.enter_scale, MapPlane.find(200000).enter_scale) == (0.5, 0.7)


def test_rotated_planes():
    # The texture is the world turned clockwise by `rotation` (home objects on the island paths, village gate)
    home = MapPlane.find(701001)
    assert home.rotation == 90 and home.texture_size == (8192, 8192)
    cu, cv = home.world_to_map(0, 0)
    u, v = home.world_to_map(10, 0)  # east -> down
    assert u == pytest.approx(cu) and v > cv
    u, v = home.world_to_map(0, 10)  # north -> right
    assert u > cu and v == pytest.approx(cv)
    village = MapPlane.find(200000)
    # Declared 2048 px, decoded 1024 px on Android
    assert village.map_size == (2048, 2048) and village.texture_size == (1024, 1024) and village.rotation == 180
    # The gate to 新芽山谷 (z 84.6, north of the centre) is at the bottom of the texture, the village road exit
    gate = next(t for t in village.teleports if t.is_gate)
    u, v = village.world_to_map(*gate.position)
    assert v > 700 and 450 < u < 650
    assert MapPlane.find(100010).parent == MapPlane.find(100000)


"""
Regions and labels
"""


def test_minimap_fix_membership():
    # Player position from the minimap captures world_idle_01/02, the label 猎影丘陵 is 18 m away
    plane = MapPlane.find(100000)
    x, z = -92.7, -511.3
    assert MapPlace.at(plane, x, z).cn == '猎影丘陵'
    assert MapRegion.at(plane, x, z).cn == '狼嚎平原'
    assert MapZone.at(plane, x, z).cn == '1-3'
    assert MapPlace.at(plane, x, z).label == MapLabel.find(10063)
    assert MapPlace.at(MapPlane.find(101000), x, z) is None


def test_hierarchy():
    for area in list(MapZone.instances.values()) + list(MapPlace.instances.values()):
        assert area.region is not None, area
        assert area.plane_id == area.region.plane_id
    for region in MapRegion.instances.values():
        assert region.parent_id == region.plane_id and region.exp > 0
    assert MapZone.find(101005).city and MapZone.find(101005).cn == '弗利斯城邦'
    assert MapPlace.find('壬阳关').region.cn == '终战之痕'


def test_labels():
    unnamed = {label.cn for label in MapLabel.instances.values() if not label.place_id}
    assert unnamed == {'河间廊桥', '日渡塔遗迹', '岩崖云峰'}
    first, second = MapLabel.find_all('繁卉之冠')
    assert (first.place.id, second.place.id) == (101039, 101040)
    for label in MapLabel.instances.values():
        if label.place is not None:
            assert label.place.cn == label.cn and label.place.label in MapLabel.find_all(label.cn)


def test_bigmap_label_fit():
    # Centres of the area labels on the big map capture adventure_map_01 (OCR boxes), 1280x720
    screen = {'沐风小径': (923.0, 33.5), '灰石遗迹': (158.5, 90.5), '风林遗迹': (1064.0, 247.5),
              '猎影丘陵': (676.0, 357.5), '残迹深涧': (816.0, 648.0), '狼行野径': (414.5, 669.5)}
    world = np.array([MapLabel.find(name).position for name in screen])
    pixels = np.array(list(screen.values()))
    ax, tx = np.polyfit(world[:, 0], pixels[:, 0], 1)
    az, tz = np.polyfit(world[:, 1], pixels[:, 1], 1)
    # screen = a * (x, -z) + t: one scale on both axes, no rotation
    assert 2.10 < ax < 2.15 and -2.15 < az < -2.10 and abs(ax + az) < 0.02
    residual = np.abs(pixels - np.stack([ax * world[:, 0] + tx, az * world[:, 1] + tz], axis=1))
    assert residual.max() < 3


"""
Teleports
"""


def test_teleports():
    node = Teleport.find('狼嚎平原·星脉节点')
    assert node.id == 1000001 and node.kind == 'star_node'
    assert node.position == (-227.322, -602.819) and node.landing == (-220.018, -611.864)
    assert node.plane.id == node.arrival_plane.id == 100000 and node.region.cn == '狼嚎平原'
    assert node.fog_mask == 'UI/MapMask/Sdf/tex_map_sdf_001_a1__ig.png'
    assert os.path.exists(os.path.join(ROOT, node.icon_file))
    assert Teleport.find(1000011).cn == '灰石遗迹·简易节点' and Teleport.find(1000011).landing == (-347.056, -343.329)
    assert Teleport.find(100101).kind == 'tower' and Teleport.find(100101).landing == (570.667, 14.167)
    # Teleports to another map: 弗利斯城邦 shows from 星识等级 25 and lands in scene 101
    city = Teleport.find(1000101)
    assert city.arrival_plane.id == 101000 and city.landing == (-250.181, 1036.996) and city.unlock == '2004#25'
    assert Teleport.find(1000100).arrival_plane.id == 200000
    # The detail title is the keyword text, the teleport comes before the gate of the same name
    assert Teleport.find('夏露露村').id == 1000100
    gates = {t.id: t.arrival_plane.id for t in Teleport.instances.values() if t.is_gate}
    assert gates == {1004003: 200000, 1004004: 101000, 1014001: 100000, 2001002: 100000}
    for t in Teleport.instances.values():
        if t.is_gate:
            assert t.landing == ()
        elif t.arrival_plane_id == t.plane_id:
            # Landing points are 3-16 m from the node
            assert 2 < np.hypot(t.position[0] - t.landing[0], t.position[1] - t.landing[1]) < 16, t
    valley = MapPlane.find(100000)
    assert len([t for t in valley.teleports if not t.is_gate]) == 15


def test_marker_types():
    node = MapMarkerType.find('星脉节点')
    assert node.id == 2 and node.filter and not node.dynamic and node.zoom == (10, 100)
    assert 'UI/Icon/MapNode/tex_icon_mapnode_csd.png' in node.icons
    assert all(os.path.exists(os.path.join(ROOT, f)) for f in node.icon_files + (node.filter_icon_file,) if f)
    assert MapMarkerType.find(91).dynamic  # 奇波蛋, placed by the server


"""
Objects
"""


def test_objects_json():
    for plane, counts in ((100000, {'chest': 67, 'star_node': 5, 'simple_node': 7, 'boss': 15, 'kibo_egg': 6,
                                    'astraxiom': 59, 'wumi': 28, 'collection_building': 19}),
                          (101000, {'chest': 9, 'star_node': 4, 'simple_node': 9, 'boss': 12, 'astraxiom': 46,
                                    'collection_building': 17})):
        data = load_objects(plane)
        assert data['plane'] == plane and data['columns'] == ['x', 'z', 'y', 'id', 'spawner', 'region', 'ref']
        for category, count in counts.items():
            assert len(data['objects'][category]) == count, (plane, category)
        keyword = MapPlane.find(plane)
        regions = {r.id for r in MapRegion.instances.values() if r.plane_id == plane}
        for category, rows in data['objects'].items():
            for x, z, y, ident, spawner, region, ref in rows:
                u, v = keyword.world_to_map(x, z)
                # A few stray bushes lie outside the map
                assert 0 <= u < keyword.texture_size[0] and 0 <= v < keyword.texture_size[1] or category == 'bush'
                assert region == 0 or region in regions
        # Teleport objects carry their marker, at the keyword position
        for x, z, *_, ref in data['objects']['star_node'] + data['objects']['simple_node']:
            teleport = Teleport.find(ref)
            assert teleport.position == pytest.approx((x, z), abs=0.06)
