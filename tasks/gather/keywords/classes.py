from dataclasses import dataclass
from typing import ClassVar, Optional, Tuple

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class GatherCategory(Keyword):
    """A tab of the 采集物 page of the big map (world_collecting_type), e.g. 浆果, 建材"""
    instances: ClassVar = {}


@dataclass(repr=False, eq=False)
class GatherItem(Keyword):
    """
    An item gathered in the open world (world_collecting), e.g. 红果, 风铜矿.
    Nodes yielding it are the objects of spawners in `spawners` (assets/map/<plane>/objects.json);
    a node can yield several items (红果 bushes also give 软木).
    """
    instances: ClassVar = {}

    # GatherCategory id
    category: int
    # common_item id, see tasks/item/keywords
    item: int
    # world_spawner ids of the nodes
    spawners: Tuple[int, ...]
    # ((plane id, number of nodes), ...) where the nodes are placed
    planes: Tuple[tuple, ...]

    @property
    def category_keyword(self) -> GatherCategory:
        return GatherCategory.instances.get(self.category)

    @property
    def item_keyword(self):
        from tasks.item.keywords import Item
        return Item.instances.get(self.item)


@dataclass(repr=False, eq=False)
class CollectionBuilding(Keyword):
    """
    A wild collection building (野外采集建筑, home_collection_world) where kibo work, e.g. 狼嚎平原伐木场.
    cn is the marker title on the big map.
    """
    instances: ClassVar = {}

    # home_building_collection_type id, e.g. 1 伐木场, 5 元素祭坛, 8 投食点
    collection_type: int
    # MapPlane / MapRegion ids
    plane_id: int
    region_id: int
    # (x, z) metres of the building object
    position: tuple
    # Object id in worldmap_<scene>
    object: int
    # home_building_collection row ids of each level, level 1 first
    levels: Tuple[int, ...]
    # world_filter_mark id of its map marker
    marker: int
    # Game path of the map icon and its template in this repo ('' if not exported)
    icon: str
    icon_file: str

    @property
    def region(self) -> Optional[Keyword]:
        from tasks.map.keywords import MapRegion
        return MapRegion.instances.get(self.region_id)
