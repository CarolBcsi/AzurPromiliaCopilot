import math
from dataclasses import dataclass
from functools import cached_property
from typing import ClassVar, Optional, Tuple

from module.ocr.keyword import Keyword

# Positions are world metres (x, z): x to the east, z to the north, as in the game tables.


def point_in_polygon(x, z, polygon):
    """
    Args:
        x (float): World x in metres
        z (float): World z in metres
        polygon (tuple): ((x, z), ...) in metres

    Returns:
        bool: True if (x, z) is inside the polygon (even-odd rule)
    """
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, z1 = polygon[i]
        x2, z2 = polygon[(i + 1) % n]
        if (z1 > z) != (z2 > z) and x < (x2 - x1) * (z - z1) / (z2 - z1) + x1:
            inside = not inside
    return inside


@dataclass(repr=False, eq=False)
class MapPlane(Keyword):
    """
    A map with a minimap texture in the client (world_area), e.g. 新芽山谷 100000.

    Texture pixels (u, v): u to the right, v down, origin at the top-left corner of the decoded texture,
    for tiled maps of the stitched tiles (tile (row, col) covers u in [col * cell, (col + 1) * cell)).
    """
    instances: ClassVar = {}

    # Scene id (world_city), 100 for 新芽山谷
    scene: int
    # 0 for a top-level map, else the plane an inner map lies in (100010 -> 100000)
    parent_id: int
    # Game path of the texture, of the overview for tiled maps, e.g. 'UI/Texture/MiniMap/tex_miniMap_100000.png'
    texture: str
    # (rows, cols, cell px) of the tiles 'tex_miniMap_<id>_<row>_<col>', row 0 at the top; () for a single texture
    tiles: tuple
    # (width, height) of the decoded texture in px, the stitched size for tiled maps
    texture_size: tuple
    # Declared mapSize; single textures decode smaller on Android (2048 declared, 1024 decoded)
    map_size: tuple
    # World (x, z) at the texture centre (mapOffset)
    centre: tuple
    # World size (x, z) in metres the texture covers (sceneSize)
    scene_size: tuple
    # Degrees the world is turned clockwise into the texture (mapRotation): home 90, village 180
    rotation: float
    # Compass needle of the minimap in degrees (northAngle)
    north: int
    # Air-wall SDF texture of the map (areaBorderLine), '' if none
    border: str
    # Zoom of the big map when it opens (enterScale), 0.5 for 新芽山谷
    enter_scale: float

    @cached_property
    def px_per_m(self) -> float:
        """Texture px per metre of the decoded texture"""
        return self.texture_size[0] / self.scene_size[0]

    @cached_property
    def _rotation(self):
        r = math.radians(self.rotation)
        return round(math.cos(r), 12), round(math.sin(r), 12)

    def world_to_map(self, x, z):
        """
        Args:
            x (float): World x in metres
            z (float): World z in metres

        Returns:
            tuple[float, float]: (u, v) texture px
        """
        k = self.px_per_m
        du, dv = (x - self.centre[0]) * k, (self.centre[1] - z) * k
        cos, sin = self._rotation
        return (self.texture_size[0] / 2 + du * cos - dv * sin,
                self.texture_size[1] / 2 + du * sin + dv * cos)

    def map_to_world(self, u, v):
        """
        Args:
            u (float): Texture x in px
            v (float): Texture y in px

        Returns:
            tuple[float, float]: World (x, z) in metres
        """
        k = self.px_per_m
        cu, cv = u - self.texture_size[0] / 2, v - self.texture_size[1] / 2
        cos, sin = self._rotation
        du, dv = cu * cos + cv * sin, cv * cos - cu * sin
        return self.centre[0] + du / k, self.centre[1] - dv / k

    def tile(self, u, v):
        """
        Returns:
            tuple[int, int]: (row, col) of the tile containing texture px (u, v)

        Raises:
            ValueError: The plane is a single texture
        """
        if not self.tiles:
            raise ValueError(f'{self} is not tiled')
        return int(v // self.tiles[2]), int(u // self.tiles[2])

    @property
    def parent(self) -> Optional['MapPlane']:
        return MapPlane.instances.get(self.parent_id)

    @classmethod
    def scene_plane(cls, scene) -> Optional['MapPlane']:
        """
        Args:
            scene (int): Scene id, e.g. the arrival scene of a teleport

        Returns:
            MapPlane: The top-level plane of the scene, None if the scene has no map
        """
        for plane in cls.instances.values():
            if plane.scene == scene and not plane.parent_id:
                return plane
        return None

    @property
    def teleports(self):
        """Teleports and gates drawn on this plane"""
        return [t for t in Teleport.instances.values() if t.plane_id == self.id]


@dataclass(repr=False, eq=False)
class MapArea(Keyword):
    """A polygon of world_area, base class of MapRegion, MapZone and MapPlace"""
    instances: ClassVar = {}

    plane_id: int
    # Parent world_area: the plane for a region, the region for a zone or place
    parent_id: int
    # ((x, z), ...) metres
    polygon: Tuple[tuple, ...]

    @cached_property
    def bbox(self):
        xs, zs = [p[0] for p in self.polygon], [p[1] for p in self.polygon]
        return min(xs), min(zs), max(xs), max(zs)

    @cached_property
    def size(self) -> float:
        """Area in square metres"""
        p, n = self.polygon, len(self.polygon)
        return abs(sum(p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1] for i in range(n))) / 2

    def contains(self, x, z) -> bool:
        x0, z0, x1, z1 = self.bbox
        return x0 <= x <= x1 and z0 <= z <= z1 and point_in_polygon(x, z, self.polygon)

    @classmethod
    def at(cls, plane, x, z):
        """
        Args:
            plane (MapPlane | int): Plane keyword or id
            x (float): World x in metres
            z (float): World z in metres

        Returns:
            The area of this class containing (x, z), the smallest one where polygons overlap, None if none
        """
        plane = plane.id if isinstance(plane, MapPlane) else int(plane)
        found = [a for a in cls.instances.values() if a.plane_id == plane and a.contains(x, z)]
        return min(found, key=lambda a: a.size) if found else None

    @property
    def plane(self) -> MapPlane:
        return MapPlane.instances.get(self.plane_id)


@dataclass(repr=False, eq=False)
class MapRegion(MapArea):
    """A region of a map, the area of one 星脉节点, e.g. 狼嚎平原"""
    instances: ClassVar = {}

    # Exploration exp of the region (地区总经验)
    exp: int
    # (x, z) metres of the region banner on the zoomed-out big map, () if none
    area_pos: tuple = ()

    @classmethod
    def at(cls, plane, x, z):
        """The region containing (x, z); where region polygons leave a gap, the region of the zone or place there"""
        region = super().at(plane, x, z)
        if region is None:
            area = MapZone.at(plane, x, z) or MapPlace.at(plane, x, z)
            region = area.region if area is not None else None
        return region


@dataclass(repr=False, eq=False)
class MapZone(MapArea):
    """A level zone inside a region (world-level / encounter zone), e.g. 1-1, 丰饶谷地2-1(45-50)"""
    instances: ClassVar = {}

    # The multiplayer city zone (弗利斯城邦 101005)
    city: bool

    @property
    def region(self) -> Optional[MapRegion]:
        return MapRegion.instances.get(self.parent_id)


@dataclass(repr=False, eq=False)
class MapPlace(MapArea):
    """A named place whose name floats in when entered, e.g. 猎影丘陵"""
    instances: ClassVar = {}

    # MapLabel id of its big-map label, 0 if none
    label_id: int

    @property
    def region(self) -> Optional[MapRegion]:
        return MapRegion.instances.get(self.parent_id)

    @property
    def label(self) -> Optional['MapLabel']:
        return MapLabel.instances.get(self.label_id)


@dataclass(repr=False, eq=False)
class MapLabel(Keyword):
    """An area label of the big map (world_borthpos type 3); names repeat (繁卉之冠), use find_all()"""
    instances: ClassVar = {}

    plane_id: int
    # (x, z) metres of the label anchor, the centre of the text on the big map
    position: tuple
    # MapPlace it names, 0 if none (河间廊桥, 日渡塔遗迹, 岩崖云峰)
    place_id: int
    region_id: int

    @property
    def plane(self) -> MapPlane:
        return MapPlane.instances.get(self.plane_id)

    @property
    def place(self) -> Optional[MapPlace]:
        return MapPlace.instances.get(self.place_id)

    @property
    def region(self) -> Optional[MapRegion]:
        return MapRegion.instances.get(self.region_id)


@dataclass(repr=False, eq=False)
class Teleport(Keyword):
    """
    A teleport of the big map (world_filter_mark), cn is the title of its detail panel, e.g. 狼嚎平原·星脉节点.
    Gates (kind 'gate') are the map-edge exits to another map, they have no landing point.
    """
    instances: ClassVar = {}

    # 'star_node' (星脉节点), 'simple_node' (简易节点), 'tower' (日渡塔遗迹) or 'gate' (跨地图传送点)
    kind: str
    # Plane the marker is drawn on
    plane_id: int
    region_id: int
    # (x, z) metres of the teleport object
    position: tuple
    # (x, z) metres where the player arrives, () for gates
    landing: tuple
    # Plane of the arrival, another map for 夏露露村 / 弗利斯城邦 and the gates
    arrival_plane_id: int
    # Condition for the marker to show, e.g. '2004#25' (星识等级 25), '' if none
    unlock: str
    # Game path of the map icon, '' for gates
    icon: str
    # Icon template in this repo, e.g. 'assets/map/icons/0123456789abcdef.webp', '' if none
    icon_file: str
    # Fog-of-war SDF revealed by this 星脉节点, '' if none
    fog_mask: str
    # Object id in worldmap_<scene>
    object: int
    # World y in metres of the teleport object and of the landing (0 for gates): the height a 3D distance on the
    # screen adds to the map's (x, z) one
    height: float = 0.
    landing_height: float = 0.
    # Not drawn on the big map while its area is under fog (world_filter_mark.mapMaskLock): the 星脉节点 of
    # 弗利斯城邦 and 夏露露村; the simple nodes and 新芽山谷's nodes show through the fog. Its area is the one of its
    # fog_mask SDF; live, 融冬湖·星脉节点 was drawn once 丰饶谷地·简易节点 of the same area was activated
    fog_hidden: bool = False

    @property
    def plane(self) -> MapPlane:
        return MapPlane.instances.get(self.plane_id)

    @property
    def arrival_plane(self) -> MapPlane:
        return MapPlane.instances.get(self.arrival_plane_id)

    @property
    def region(self) -> Optional[MapRegion]:
        return MapRegion.instances.get(self.region_id)

    @property
    def is_gate(self) -> bool:
        return self.kind == 'gate'


@dataclass(repr=False, eq=False)
class ScenePoint(Keyword):
    """
    A point the game moves the player to (world_borthpos): where a quest's transfer puts the player
    (QuestAction.transfer), where a quest's HUD tracker teleports to, where a SceneDoor lands. cn is its name,
    often ''.
    """
    instances: ClassVar = {}

    scene: int
    # Plane of the scene, 0 if the scene has no map (a dungeon)
    plane_id: int
    # (x, z) metres and the world y
    position: tuple
    height: float
    # Facing in degrees
    yaw: float
    # world_borthpos.type: 1 a scene's main birth point, 2 a transfer point, 3 a place name, 4 a dungeon point
    type: int

    @property
    def plane(self) -> Optional[MapPlane]:
        return MapPlane.instances.get(self.plane_id)


@dataclass(repr=False, eq=False)
class SceneDoor(Keyword):
    """
    An object that moves the player to another scene when used (world_interact action 10, transferScene), e.g. the
    door of 弗利斯领主家 in 弗利斯城邦 and the house's exit. cn is the name of the plane it leads to ('' for a scene
    without a map); the interaction row's text is `action` (传送).
    Its id is scene * 10_000_000 + object (the object ids are per scene).
    """
    instances: ClassVar = {}

    scene: int
    # Plane and region the object stands on
    plane_id: int
    region_id: int
    # (x, z) metres of the object and its world y
    position: tuple
    height: float
    # Object id in worldmap_<scene>
    object: int
    # The interaction row: its text, e.g. '传送', and its world_interact id
    action: str
    interact: int
    # ScenePoint where the player lands: its id, scene, plane (0 if the scene has no map), (x, z) and y
    target: int
    arrival_scene: int
    arrival_plane_id: int
    landing: tuple
    landing_height: float
    # Raw conditions for the object to be placed / removed, '' if none
    appear: str = ''
    disappear: str = ''

    @property
    def plane(self) -> Optional[MapPlane]:
        return MapPlane.instances.get(self.plane_id)

    @property
    def arrival_plane(self) -> Optional[MapPlane]:
        return MapPlane.instances.get(self.arrival_plane_id)

    @property
    def target_point(self) -> Optional[ScenePoint]:
        return ScenePoint.instances.get(self.target)

    @classmethod
    def into(cls, plane_id) -> list:
        """Doors that lead into a plane, e.g. SceneDoor.into(263000): the door of 弗利斯领主家 in 弗利斯城邦"""
        return [door for door in cls.instances.values() if door.arrival_plane_id == plane_id]

    @classmethod
    def out_of(cls, plane_id) -> list:
        """Doors standing on a plane"""
        return [door for door in cls.instances.values() if door.plane_id == plane_id]


@dataclass(repr=False, eq=False)
class MapMarkerType(Keyword):
    """A marker category of the big map filter (world_filter), e.g. 星脉节点, 野外采集建筑"""
    instances: ClassVar = {}

    # Game paths of the map icons used by the markers of this type
    icons: Tuple[str, ...]
    # Icon templates in this repo, same order as icons, '' if not exported
    icon_files: Tuple[str, ...]
    # Icon in the filter list, '' if none
    filter_icon: str
    filter_icon_file: str
    # Listed in the big-map filter
    filter: bool
    # Markers are placed by the server (dynamic), not in the tables
    dynamic: bool
    # (min, max) zoom range where the markers show (resizingShow)
    zoom: tuple


@dataclass(repr=False, eq=False)
class WorldInteraction(Keyword):
    """
    A row the world HUD offers next to a thing (world_interact), e.g. 激活星脉节点 31, 特殊兑换 1011, 开启宝箱,
    奇波对决·{0} (the {0} is a name the game fills in). Several ids share a text.
    """
    instances: ClassVar = {}

    # interactAction of the game: what the row does (1 talk, 7 shop, 13 activate ...)
    action: int
    # abilityPath: conversation, shop, ...
    ability: str
    priority: int
    # Metres from the thing at which the row shows
    range: float
    icon: str = ''

    @classmethod
    def with_text(cls, text):
        """
        Returns:
            list[WorldInteraction]: The rows with this Chinese text, by id
        """
        return sorted((k for k in cls.instances.values() if k.cn == text), key=lambda k: k.id)


@dataclass(repr=False, eq=False)
class WorldGate(Keyword):
    """
    A placed object of an open-world scene that closes or changes ground until a quest step removes it, or for good:
    an air wall (the storm wall before 迹影崖谷, where the companion says 呜哇…那边看起来很不妙…), a buff zone (a box
    putting a buff on whoever is inside, the Suya poison of 迹影崖谷), a weather sphere. cn is the companion's line at
    the wall, '' if none. Positions are world metres.
    """
    instances: ClassVar = {}

    # 'air_wall', 'buff_zone' or 'weather'
    kind: str
    plane_id: int
    # (x, z) of the object and its height; whole-map walls stand at the map's origin
    position: tuple
    height: float
    # MapRegion ids of the ground a wall closes: the regions that lose more than half of the ground reached from the
    # map's arrival point when the wall stands (world_gates encloses); () for buff zones, weather and border walls
    regions: Tuple[int, ...]
    # Conditions that place and remove it as the scene table has them, '' if none, e.g. '12045#106019#4'
    # (CompleteTaskStep: quest 106019 歧路分途, its graph node 4)
    appear: str
    disappear: str
    # A quest turns it on (initStatus 1): it is not there outside that quest
    initially_off: bool
    # ((x, z), ...) corners of the ground a box closes: a buff zone's trigger box, a box wall; () if none
    footprint: Tuple[tuple, ...] = ()
    # Buff zones: the buff (world_buff id) or the area-trigger config file they apply
    buff: int = 0
    trigger: str = ''
    # Prefab of the object, e.g. 'pre_airwall_forestfield_01_storm.prefab'
    resource: str = ''
    # Permanent walls: the closed wall line ((x, z), ...), and whether it holds the map's arrival point (the map's
    # border: the ground is inside) or not (a ring: the ground inside is closed); () / False for other gates
    loop: Tuple[tuple, ...] = ()
    keeps_inside: bool = False
    # Permanent walls: ((MapRegion id, share), ...) of each region's ground reached from the map's arrival point behind
    # every permanent wall; a region mostly outside the border is not reachable in this client (终战之痕 0.07)
    region_reach: Tuple[tuple, ...] = ()

    @property
    def plane(self):
        return MapPlane.instances.get(self.plane_id)

    @property
    def closes_ground(self) -> bool:
        """A wall or buff zone with ground to close (regions or a footprint), that stands without a quest turning it
        on"""
        return (self.kind in ('air_wall', 'buff_zone') and not self.initially_off
                and bool(self.regions or self.footprint))

    @property
    def opens_at(self) -> tuple:
        """
        Returns:
            tuple: (quest id, graph node) of the CompleteTaskStep that removes it, (quest id, 0) for a CompleteTask,
                () when nothing in the data removes it
        """
        parts = self.disappear.split('#')
        if parts[0] == '12045' and len(parts) >= 3:
            return int(parts[1]), int(parts[2])
        if parts[0] == '2007' and len(parts) >= 2:
            return int(parts[1]), 0
        return ()

    def is_up(self, done) -> bool:
        """
        Args:
            done (callable): condition str -> True (the account meets it), False (it does not), None (unknown),
                e.g. done('12045#106019#4')

        Returns:
            bool: The gate stands for that account: it is down only when its disappear condition is known met or its
                appear condition known not met, an unknown condition keeps it up (not provably open stays closed)
        """
        if self.initially_off:
            return False
        if self.disappear and done(self.disappear) is True:
            return False
        return not (self.appear and done(self.appear) is False)

    def covers(self, x, z) -> bool:
        """If (x, z) is ground this gate closes: inside its regions, or inside its footprint"""
        if self.footprint and point_in_polygon(x, z, self.footprint):
            return True
        return any(MapRegion.instances[r].contains(x, z) for r in self.regions if r in MapRegion.instances)


def in_playable(plane, x, z) -> bool:
    """
    If (x, z) is on the ground the permanent walls of the plane leave: inside its border loops, outside its rings.
    Planes without wall data count as playable everywhere.
    """
    plane = plane.id if isinstance(plane, MapPlane) else int(plane)
    for gate in WorldGate.instances.values():
        if gate.plane_id == plane and gate.loop and point_in_polygon(x, z, gate.loop) != gate.keeps_inside:
            return False
    return True


def region_reach(region) -> float:
    """
    Args:
        region (MapRegion | int):

    Returns:
        float: Share of the region's ground reached from its map's arrival point behind the permanent walls, 1.0 when
            the data has none
    """
    ident = region.id if isinstance(region, MapRegion) else int(region)
    for gate in WorldGate.instances.values():
        found = dict(gate.region_reach).get(ident)
        if found is not None:
            return found
    return 1.0


def closed_gates(plane, done):
    """
    Args:
        plane (MapPlane | int):
        done (callable): condition str -> True / False / None (unknown) for the account, see WorldGate.is_up

    Returns:
        list[WorldGate]: The gates of the plane that close ground for the account
    """
    plane = plane.id if isinstance(plane, MapPlane) else int(plane)
    return [g for g in WorldGate.instances.values()
            if g.plane_id == plane and g.closes_ground and g.is_up(done)]
