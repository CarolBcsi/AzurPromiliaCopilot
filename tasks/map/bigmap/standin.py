"""
Stand-in of the map keywords (MapPlane, Teleport, MapLabel) until tasks/map/keywords of the mapdata track
lands on main: same class names, fields and units, data from the prototype samples of the world data
research (CN 1.0.1, resources 3292500). Switch in tasks/map/bigmap/keywords.py, then delete this file.
"""
from dataclasses import dataclass
from typing import Tuple

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class MapPlane(Keyword):
    """A map with a texture: world_area rows with areaMap (100000 新芽山谷, 101000 弗利斯城邦, 200000 夏露露村)"""
    scene: int
    parent_id: int
    texture: str
    # (rows, cols, cell px) of a tiled texture, () for a single picture
    tiles: tuple
    # Decoded texture size (w, h) in px, stitched for tiled maps
    texture_size: tuple
    # Declared size, world_area.mapSize
    map_size: tuple
    # World (x, z) of the texture centre, world_area.mapOffset
    centre: tuple
    # World size (x, z) in metres covered by the texture
    scene_size: tuple
    # Degrees, the texture is drawn as is and the world turns around the centre
    rotation: float
    north: float
    border: str
    # Zoom of the big map when it opens, world_area.enterScale
    enter_scale: float

    @property
    def px_per_m(self) -> float:
        """Decoded texture px per metre"""
        return self.texture_size[0] / self.scene_size[0]

    def world_to_map(self, x, z) -> Tuple[float, float]:
        """
        World metres to texture px, u to the right, v down, origin at the top left of the texture.
        Rotation 180 (夏露露村) is verified on a big map capture, other rotations are not used yet.
        """
        dx, dz = x - self.centre[0], z - self.centre[1]
        if self.rotation == 180:
            dx, dz = -dx, -dz
        k = self.px_per_m
        return (dx + self.scene_size[0] / 2) * k, (self.scene_size[1] / 2 - dz) * k

    def map_to_world(self, u, v) -> Tuple[float, float]:
        k = self.px_per_m
        dx, dz = u / k - self.scene_size[0] / 2, self.scene_size[1] / 2 - v / k
        if self.rotation == 180:
            dx, dz = -dx, -dz
        return dx + self.centre[0], dz + self.centre[1]

    @property
    def teleports(self):
        """Teleports drawn on this map"""
        return [t for t in Teleport.instances.values() if t.plane_id == self.id]

    @classmethod
    def scene_plane(cls, scene):
        for plane in cls.instances.values():
            if plane.scene == scene and not plane.parent_id:
                return plane
        return None


@dataclass(repr=False, eq=False)
class Teleport(Keyword):
    """
    A teleport of the big map, world_filter_mark of type 2 (星脉节点), 44 (简易节点), 201 (日渡塔) and
    16 (scene gate, kind 'gate', no landing). cn is the title of the big map detail panel.
    """
    # star_node | simple_node | tower | gate
    kind: str
    # Map the marker is drawn on
    plane_id: int
    region_id: int
    # World (x, z) of the node object, where its icon is drawn
    position: tuple
    # World (x, z) of the landing point, () for gates
    landing: tuple
    # Map of the landing point, the cross-map nodes land on another map
    arrival_plane_id: int
    # Condition to show the marker, e.g. 2004#25 (星识等级 25), '' if none
    unlock: str
    icon: str
    icon_file: str
    fog_mask: str

    @property
    def plane(self) -> MapPlane:
        return MapPlane.instances.get(self.plane_id)

    @property
    def arrival_plane(self) -> MapPlane:
        return MapPlane.instances.get(self.arrival_plane_id)


@dataclass(repr=False, eq=False)
class MapLabel(Keyword):
    """An area name written on the big map, world_borthpos type 3"""
    plane_id: int
    # World (x, z) of the label, the centre of the text
    position: tuple
    place_id: int
    region_id: int

    @property
    def plane(self) -> MapPlane:
        return MapPlane.instances.get(self.plane_id)


# 新芽山谷
MapPlane_100000 = MapPlane(
    id=100000,
    name='MapPlane_100000',
    cn='新芽山谷',
    en='',
    jp='',
    scene=100,
    parent_id=0,
    texture='UI/Texture/MiniMap/tex_miniMap_100000.png',
    tiles=(8, 8, 1024),
    texture_size=(8192, 8192),
    map_size=(8192, 8192),
    centre=(11, -44),
    scene_size=(2100, 2100),
    rotation=0,
    north=0,
    border='',
    enter_scale=0.5,
)
# 弗利斯城邦
MapPlane_101000 = MapPlane(
    id=101000,
    name='MapPlane_101000',
    cn='弗利斯城邦',
    en='',
    jp='',
    scene=101,
    parent_id=0,
    texture='UI/Texture/MiniMap/tex_miniMap_101000.png',
    tiles=(8, 8, 1024),
    texture_size=(8192, 8192),
    map_size=(8192, 8192),
    centre=(600, 600),
    scene_size=(2500, 2500),
    rotation=0,
    north=0,
    border='',
    enter_scale=0.5,
)
# 夏露露村
MapPlane_200000 = MapPlane(
    id=200000,
    name='MapPlane_200000',
    cn='夏露露村',
    en='',
    jp='',
    scene=200,
    parent_id=0,
    texture='UI/Texture/MiniMap/tex_miniMap_200000.png',
    tiles=(),
    texture_size=(1024, 1024),
    map_size=(2048, 2048),
    centre=(20, -2.289),
    scene_size=(350, 350),
    rotation=180,
    north=180,
    border='',
    enter_scale=0.7,
)
# 日渡尘影·日渡塔遗迹
Teleport_100101 = Teleport(
    id=100101,
    name='Teleport_100101',
    cn='日渡尘影·日渡塔遗迹',
    en='',
    jp='',
    kind='tower',
    plane_id=100000,
    region_id=100003,
    position=(580.79, 12.26),
    landing=(570.667, 14.167),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_abbys_mapmark#abbys_mapmark#abbys_mapmark.png',
    icon_file='',
    fog_mask='',
)
# 狼嚎平原·星脉节点
Teleport_1000001 = Teleport(
    id=1000001,
    name='Teleport_1000001',
    cn='狼嚎平原·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100004,
    position=(-227.322, -602.819),
    landing=(-220.018, -611.864),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_001_a1__ig.png',
)
# 倚风林地·星脉节点
Teleport_1000002 = Teleport(
    id=1000002,
    name='Teleport_1000002',
    cn='倚风林地·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100001,
    position=(294.741, -347.958),
    landing=(293.54, -338.08),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_001_a2__ig.png',
)
# 雾叶密林·星脉节点
Teleport_1000003 = Teleport(
    id=1000003,
    name='Teleport_1000003',
    cn='雾叶密林·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100002,
    position=(-396.04, -57.11),
    landing=(-384.18, -60.42),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_001_a3__ig.png',
)
# 缘岩山地·星脉节点
Teleport_1000004 = Teleport(
    id=1000004,
    name='Teleport_1000004',
    cn='缘岩山地·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100003,
    position=(443.442, -106.851),
    landing=(437.53, -115.88),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_001_a4__ig.png',
)
# 迹影崖谷·星脉节点
Teleport_1000005 = Teleport(
    id=1000005,
    name='Teleport_1000005',
    cn='迹影崖谷·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100005,
    position=(-69.121, 456.501),
    landing=(-77.51, 448.35),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_001_a5__ig.png',
)
# 灰石遗迹·简易节点
Teleport_1000011 = Teleport(
    id=1000011,
    name='Teleport_1000011',
    cn='灰石遗迹·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100004,
    position=(-355.96, -340.85),
    landing=(-347.056, -343.329),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 残迹深涧·简易节点
Teleport_1000012 = Teleport(
    id=1000012,
    name='Teleport_1000012',
    cn='残迹深涧·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100004,
    position=(-19.07, -591.02),
    landing=(-32.184, -584.164),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 沐风小径·简易节点
Teleport_1000013 = Teleport(
    id=1000013,
    name='Teleport_1000013',
    cn='沐风小径·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100001,
    position=(103.171, -334.704),
    landing=(91.075, -330.161),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 风障山坞·简易节点
Teleport_1000014 = Teleport(
    id=1000014,
    name='Teleport_1000014',
    cn='风障山坞·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100003,
    position=(356.8, 26.64),
    landing=(354.03, 30.06),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 唤雷遗迹·简易节点
Teleport_1000015 = Teleport(
    id=1000015,
    name='Teleport_1000015',
    cn='唤雷遗迹·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100005,
    position=(122.95, 515.04),
    landing=(123.722, 523.764),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 帝那图姆·简易节点
Teleport_1000016 = Teleport(
    id=1000016,
    name='Teleport_1000016',
    cn='帝那图姆·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100005,
    position=(-409.62, 381.16),
    landing=(-407.64, 369.07),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 幽湾白陵·简易节点
Teleport_1000017 = Teleport(
    id=1000017,
    name='Teleport_1000017',
    cn='幽湾白陵·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=100000,
    region_id=100005,
    position=(-47.93, 733.08),
    landing=(-50, 740),
    arrival_plane_id=100000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 夏露露村
Teleport_1000100 = Teleport(
    id=1000100,
    name='Teleport_1000100',
    cn='夏露露村',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100004,
    position=(-124.6, -1016.9),
    landing=(-19.89, -56.4),
    arrival_plane_id=200000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='',
)
# 弗利斯城邦
Teleport_1000101 = Teleport(
    id=1000101,
    name='Teleport_1000101',
    cn='弗利斯城邦',
    en='',
    jp='',
    kind='star_node',
    plane_id=100000,
    region_id=100001,
    position=(289.65, -683.8),
    landing=(-250.181, 1036.996),
    arrival_plane_id=101000,
    unlock='2004#25',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='',
)
# 夏露露村
Teleport_1004003 = Teleport(
    id=1004003,
    name='Teleport_1004003',
    cn='夏露露村',
    en='',
    jp='',
    kind='gate',
    plane_id=100000,
    region_id=100004,
    position=(-126.6, -1036.4),
    landing=(),
    arrival_plane_id=0,
    unlock='',
    icon='',
    icon_file='',
    fog_mask='',
)
# 弗利斯城邦
Teleport_1004004 = Teleport(
    id=1004004,
    name='Teleport_1004004',
    cn='弗利斯城邦',
    en='',
    jp='',
    kind='gate',
    plane_id=100000,
    region_id=100001,
    position=(287.128, -711.783),
    landing=(),
    arrival_plane_id=0,
    unlock='',
    icon='',
    icon_file='',
    fog_mask='',
)
# 贡多洛镇·简易节点
Teleport_1010001 = Teleport(
    id=1010001,
    name='Teleport_1010001',
    cn='贡多洛镇·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101001,
    position=(648.93, 574.6),
    landing=(658, 576.53),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 融冬湖·星脉节点
Teleport_1010002 = Teleport(
    id=1010002,
    name='Teleport_1010002',
    cn='融冬湖·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=101000,
    region_id=101002,
    position=(430.802, 1220.713),
    landing=(427.105, 1208.387),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_002_a2__ig.png',
)
# 弗利斯城·星脉节点
Teleport_1010003 = Teleport(
    id=1010003,
    name='Teleport_1010003',
    cn='弗利斯城·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=101000,
    region_id=101001,
    position=(240.78, 811.93),
    landing=(227.894, 816.52),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_002_a1__ig.png',
)
# 迷迹森林·星脉节点
Teleport_1010004 = Teleport(
    id=1010004,
    name='Teleport_1010004',
    cn='迷迹森林·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=101000,
    region_id=101003,
    position=(97.63, 313.72),
    landing=(87, 316.79),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_002_a3__ig.png',
)
# 终战之痕·星脉节点
Teleport_1010005 = Teleport(
    id=1010005,
    name='Teleport_1010005',
    cn='终战之痕·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=101000,
    region_id=101004,
    position=(648.8, 90.41),
    landing=(640.98, 80.76),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='UI/MapMask/Sdf/tex_map_sdf_002_a4__ig.png',
)
# 护林员之家·简易节点
Teleport_1010006 = Teleport(
    id=1010006,
    name='Teleport_1010006',
    cn='护林员之家·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101002,
    position=(19.893, 1227.058),
    landing=(16.056, 1225.644),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 缤纷巡游团·简易节点
Teleport_1010007 = Teleport(
    id=1010007,
    name='Teleport_1010007',
    cn='缤纷巡游团·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101001,
    position=(-33.876, 630.741),
    landing=(-38.54, 630.14),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 花林幽境·简易节点
Teleport_1010008 = Teleport(
    id=1010008,
    name='Teleport_1010008',
    cn='花林幽境·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101003,
    position=(-144.141, 89.094),
    landing=(-140.267, 88.819),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 壬阳关·简易节点
Teleport_1010009 = Teleport(
    id=1010009,
    name='Teleport_1010009',
    cn='壬阳关·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101004,
    position=(916.795, -115.852),
    landing=(915.654, -113.323),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 执言者祭坛·简易节点
Teleport_1010010 = Teleport(
    id=1010010,
    name='Teleport_1010010',
    cn='执言者祭坛·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101002,
    position=(676.504, 1092.358),
    landing=(676.564, 1096.729),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 融冬飞瀑·简易节点
Teleport_1010011 = Teleport(
    id=1010011,
    name='Teleport_1010011',
    cn='融冬飞瀑·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101002,
    position=(395.66, 1454.79),
    landing=(398.9, 1453.51),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 瀑布湖·简易节点
Teleport_1010012 = Teleport(
    id=1010012,
    name='Teleport_1010012',
    cn='瀑布湖·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101003,
    position=(368.742, -155.982),
    landing=(365.55, -151.33),
    arrival_plane_id=101000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 丰饶谷地·简易节点
Teleport_1010014 = Teleport(
    id=1010014,
    name='Teleport_1010014',
    cn='丰饶谷地·简易节点',
    en='',
    jp='',
    kind='simple_node',
    plane_id=101000,
    region_id=101001,
    position=(-133.79, 1077.22),
    landing=(-133.66, 1074.86),
    arrival_plane_id=101000,
    unlock='2004#25',
    icon='UI/Icon/MapNode/tex_icon_mapnode_cjcsd.png',
    icon_file='',
    fog_mask='',
)
# 新芽山谷
Teleport_1014001 = Teleport(
    id=1014001,
    name='Teleport_1014001',
    cn='新芽山谷',
    en='',
    jp='',
    kind='gate',
    plane_id=101000,
    region_id=0,
    position=(-289.279, 1056.967),
    landing=(),
    arrival_plane_id=0,
    unlock='',
    icon='',
    icon_file='',
    fog_mask='',
)
# 夏露露村·星脉节点
Teleport_2000001 = Teleport(
    id=2000001,
    name='Teleport_2000001',
    cn='夏露露村·星脉节点',
    en='',
    jp='',
    kind='star_node',
    plane_id=200000,
    region_id=0,
    position=(-29.11, -61.35),
    landing=(-19.89, -56.4),
    arrival_plane_id=200000,
    unlock='',
    icon='UI/Icon/MapNode/tex_icon_mapnode_csd.png',
    icon_file='',
    fog_mask='',
)
# 新芽山谷
Teleport_2001002 = Teleport(
    id=2001002,
    name='Teleport_2001002',
    cn='新芽山谷',
    en='',
    jp='',
    kind='gate',
    plane_id=200000,
    region_id=0,
    position=(7.8, 84.6),
    landing=(),
    arrival_plane_id=0,
    unlock='',
    icon='',
    icon_file='',
    fog_mask='',
)
# 狼行野径
MapLabel_10060 = MapLabel(
    id=10060,
    name='MapLabel_10060',
    cn='狼行野径',
    en='',
    jp='',
    plane_id=100000,
    position=(-199.274, -656.807),
    place_id=100056,
    region_id=100004,
)
# 残迹深涧
MapLabel_10062 = MapLabel(
    id=10062,
    name='MapLabel_10062',
    cn='残迹深涧',
    en='',
    jp='',
    plane_id=100000,
    position=(-8.613, -645.457),
    place_id=100057,
    region_id=100004,
)
# 猎影丘陵
MapLabel_10063 = MapLabel(
    id=10063,
    name='MapLabel_10063',
    cn='猎影丘陵',
    en='',
    jp='',
    plane_id=100000,
    position=(-74.875, -510.392),
    place_id=100055,
    region_id=100004,
)
# 灰石遗迹
MapLabel_10064 = MapLabel(
    id=10064,
    name='MapLabel_10064',
    cn='灰石遗迹',
    en='',
    jp='',
    plane_id=100000,
    position=(-318.969, -385.088),
    place_id=100053,
    region_id=100004,
)
# 卡拉玛娜之畔
MapLabel_10065 = MapLabel(
    id=10065,
    name='MapLabel_10065',
    cn='卡拉玛娜之畔',
    en='',
    jp='',
    plane_id=100000,
    position=(-178.099, -274.266),
    place_id=100052,
    region_id=100004,
)
# 沐风小径
MapLabel_10066 = MapLabel(
    id=10066,
    name='MapLabel_10066',
    cn='沐风小径',
    en='',
    jp='',
    plane_id=100000,
    position=(41.764, -358.315),
    place_id=100034,
    region_id=100001,
)
# 风林遗迹
MapLabel_10067 = MapLabel(
    id=10067,
    name='MapLabel_10067',
    cn='风林遗迹',
    en='',
    jp='',
    plane_id=100000,
    position=(106.8, -458.7),
    place_id=100032,
    region_id=100001,
)
# 鸣风森林
MapLabel_10068 = MapLabel(
    id=10068,
    name='MapLabel_10068',
    cn='鸣风森林',
    en='',
    jp='',
    plane_id=100000,
    position=(245.238, -513.489),
    place_id=100030,
    region_id=100001,
)
# 木扎卡台地
MapLabel_10069 = MapLabel(
    id=10069,
    name='MapLabel_10069',
    cn='木扎卡台地',
    en='',
    jp='',
    plane_id=100000,
    position=(312.4, -329.33),
    place_id=100033,
    region_id=100001,
)
# 水瀑林壑
MapLabel_10070 = MapLabel(
    id=10070,
    name='MapLabel_10070',
    cn='水瀑林壑',
    en='',
    jp='',
    plane_id=100000,
    position=(-515.81, -102.429),
    place_id=100036,
    region_id=100002,
)
# 常青之庭
MapLabel_10071 = MapLabel(
    id=10071,
    name='MapLabel_10071',
    cn='常青之庭',
    en='',
    jp='',
    plane_id=100000,
    position=(-595.6, 36.4),
    place_id=100035,
    region_id=100002,
)
# 河间廊桥
MapLabel_10072 = MapLabel(
    id=10072,
    name='MapLabel_10072',
    cn='河间廊桥',
    en='',
    jp='',
    plane_id=100000,
    position=(-445.476, 93.588),
    place_id=0,
    region_id=0,
)
# 雾梦幽境
MapLabel_10073 = MapLabel(
    id=10073,
    name='MapLabel_10073',
    cn='雾梦幽境',
    en='',
    jp='',
    plane_id=100000,
    position=(-306.87, 111.223),
    place_id=100037,
    region_id=100002,
)
# 屹湖湾地
MapLabel_10074 = MapLabel(
    id=10074,
    name='MapLabel_10074',
    cn='屹湖湾地',
    en='',
    jp='',
    plane_id=100000,
    position=(-483.074, 192.21),
    place_id=100038,
    region_id=100002,
)
# 飞翼高台
MapLabel_10075 = MapLabel(
    id=10075,
    name='MapLabel_10075',
    cn='飞翼高台',
    en='',
    jp='',
    plane_id=100000,
    position=(449.272, -307.596),
    place_id=100044,
    region_id=100003,
)
# 泪焰山麓
MapLabel_10076 = MapLabel(
    id=10076,
    name='MapLabel_10076',
    cn='泪焰山麓',
    en='',
    jp='',
    plane_id=100000,
    position=(410.561, -114.937),
    place_id=100039,
    region_id=100003,
)
# 日渡塔遗迹
MapLabel_10077 = MapLabel(
    id=10077,
    name='MapLabel_10077',
    cn='日渡塔遗迹',
    en='',
    jp='',
    plane_id=100000,
    position=(621.254, 7.31),
    place_id=0,
    region_id=0,
)
# 坚岩隧洞
MapLabel_10078 = MapLabel(
    id=10078,
    name='MapLabel_10078',
    cn='坚岩隧洞',
    en='',
    jp='',
    plane_id=100000,
    position=(582.9, -140.5),
    place_id=100040,
    region_id=100003,
)
# 风障山坞
MapLabel_10079 = MapLabel(
    id=10079,
    name='MapLabel_10079',
    cn='风障山坞',
    en='',
    jp='',
    plane_id=100000,
    position=(379.153, 85.323),
    place_id=100043,
    region_id=100003,
)
# 岩崖云峰
MapLabel_10080 = MapLabel(
    id=10080,
    name='MapLabel_10080',
    cn='岩崖云峰',
    en='',
    jp='',
    plane_id=100000,
    position=(294.632, 184.709),
    place_id=0,
    region_id=0,
)
# 断风磐外崖
MapLabel_10084 = MapLabel(
    id=10084,
    name='MapLabel_10084',
    cn='断风磐外崖',
    en='',
    jp='',
    plane_id=100000,
    position=(620.9, -288.1),
    place_id=100042,
    region_id=100003,
)
# 源流之地
MapLabel_10090 = MapLabel(
    id=10090,
    name='MapLabel_10090',
    cn='源流之地',
    en='',
    jp='',
    plane_id=100000,
    position=(103.002, 705.539),
    place_id=100049,
    region_id=100005,
)
# 帝那图姆
MapLabel_10091 = MapLabel(
    id=10091,
    name='MapLabel_10091',
    cn='帝那图姆',
    en='',
    jp='',
    plane_id=100000,
    position=(-569.719, 493.957),
    place_id=100046,
    region_id=100005,
)
# 幽湾白陵
MapLabel_10092 = MapLabel(
    id=10092,
    name='MapLabel_10092',
    cn='幽湾白陵',
    en='',
    jp='',
    plane_id=100000,
    position=(-135.019, 663.796),
    place_id=100048,
    region_id=100005,
)
# 唤雷遗迹
MapLabel_10093 = MapLabel(
    id=10093,
    name='MapLabel_10093',
    cn='唤雷遗迹',
    en='',
    jp='',
    plane_id=100000,
    position=(162.741, 524.031),
    place_id=100050,
    region_id=100005,
)
# 隐翳废墟
MapLabel_10094 = MapLabel(
    id=10094,
    name='MapLabel_10094',
    cn='隐翳废墟',
    en='',
    jp='',
    plane_id=100000,
    position=(-153.249, 438.197),
    place_id=100047,
    region_id=100005,
)
# 群鹰险崖
MapLabel_10095 = MapLabel(
    id=10095,
    name='MapLabel_10095',
    cn='群鹰险崖',
    en='',
    jp='',
    plane_id=100000,
    position=(253.132, 310.586),
    place_id=100051,
    region_id=100005,
)
# 羽落峡坪
MapLabel_10096 = MapLabel(
    id=10096,
    name='MapLabel_10096',
    cn='羽落峡坪',
    en='',
    jp='',
    plane_id=100000,
    position=(564.5, 53.2),
    place_id=100041,
    region_id=100003,
)
# 缤纷巡游团
MapLabel_10149 = MapLabel(
    id=10149,
    name='MapLabel_10149',
    cn='缤纷巡游团',
    en='',
    jp='',
    plane_id=101000,
    position=(-135.5, 628.68),
    place_id=101028,
    region_id=101003,
)
# 奥察杜庄园
MapLabel_10150 = MapLabel(
    id=10150,
    name='MapLabel_10150',
    cn='奥察杜庄园',
    en='',
    jp='',
    plane_id=101000,
    position=(20.288, 862.29),
    place_id=101027,
    region_id=101001,
)
# 伊欧力克大风车
MapLabel_10151 = MapLabel(
    id=10151,
    name='MapLabel_10151',
    cn='伊欧力克大风车',
    en='',
    jp='',
    plane_id=101000,
    position=(121.27, 1122.81),
    place_id=101036,
    region_id=101001,
)
# 护林员之家
MapLabel_10152 = MapLabel(
    id=10152,
    name='MapLabel_10152',
    cn='护林员之家',
    en='',
    jp='',
    plane_id=101000,
    position=(9.85, 1247.88),
    place_id=101038,
    region_id=101001,
)
# 繁卉之冠
MapLabel_10153 = MapLabel(
    id=10153,
    name='MapLabel_10153',
    cn='繁卉之冠',
    en='',
    jp='',
    plane_id=101000,
    position=(-147.57, 1256.5),
    place_id=101039,
    region_id=101001,
)
# 执言者祭坛
MapLabel_10154 = MapLabel(
    id=10154,
    name='MapLabel_10154',
    cn='执言者祭坛',
    en='',
    jp='',
    plane_id=101000,
    position=(618.55, 1215.97),
    place_id=101041,
    region_id=101002,
)
# 灯炭镇
MapLabel_10155 = MapLabel(
    id=10155,
    name='MapLabel_10155',
    cn='灯炭镇',
    en='',
    jp='',
    plane_id=101000,
    position=(755.77, 1006.8),
    place_id=101042,
    region_id=101002,
)
# 弗利斯城邦
MapLabel_10156 = MapLabel(
    id=10156,
    name='MapLabel_10156',
    cn='弗利斯城邦',
    en='',
    jp='',
    plane_id=101000,
    position=(294.28, 788.61),
    place_id=101026,
    region_id=101001,
)
# 繁卉之冠
MapLabel_10157 = MapLabel(
    id=10157,
    name='MapLabel_10157',
    cn='繁卉之冠',
    en='',
    jp='',
    plane_id=101000,
    position=(1175.55, 1219.1),
    place_id=101039,
    region_id=101001,
)
# 贡多洛镇
MapLabel_10159 = MapLabel(
    id=10159,
    name='MapLabel_10159',
    cn='贡多洛镇',
    en='',
    jp='',
    plane_id=101000,
    position=(530.88, 482.27),
    place_id=101029,
    region_id=101001,
)
# 乡思泽
MapLabel_10160 = MapLabel(
    id=10160,
    name='MapLabel_10160',
    cn='乡思泽',
    en='',
    jp='',
    plane_id=101000,
    position=(567.73, -24.66),
    place_id=101030,
    region_id=101004,
)
# 壬阳关
MapLabel_10161 = MapLabel(
    id=10161,
    name='MapLabel_10161',
    cn='壬阳关',
    en='',
    jp='',
    plane_id=101000,
    position=(871.95, -107.47),
    place_id=0,
    region_id=0,
)
# 试炼之石
MapLabel_10162 = MapLabel(
    id=10162,
    name='MapLabel_10162',
    cn='试炼之石',
    en='',
    jp='',
    plane_id=101000,
    position=(277.69, 125.74),
    place_id=101031,
    region_id=101003,
)
# 花林幽境
MapLabel_10163 = MapLabel(
    id=10163,
    name='MapLabel_10163',
    cn='花林幽境',
    en='',
    jp='',
    plane_id=101000,
    position=(6.36, 194.84),
    place_id=101034,
    region_id=101003,
)
# 追忆原野
MapLabel_10164 = MapLabel(
    id=10164,
    name='MapLabel_10164',
    cn='追忆原野',
    en='',
    jp='',
    plane_id=101000,
    position=(-375.44, -184.39),
    place_id=101035,
    region_id=101003,
)
# 先行者哨站
MapLabel_10165 = MapLabel(
    id=10165,
    name='MapLabel_10165',
    cn='先行者哨站',
    en='',
    jp='',
    plane_id=101000,
    position=(-367.18, 132.108),
    place_id=101033,
    region_id=101003,
)
