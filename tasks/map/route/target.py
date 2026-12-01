"""
Route targets from the game data: what to visit on a plane, with the respawn information of each object.

    from tasks.gather.keywords import GatherItem
    from tasks.map.route.target import select_targets
    targets = select_targets(100000, items=[GatherItem.find('风铜矿')], categories=['chest'])
"""
from dataclasses import dataclass
from typing import Iterable, Optional

from tasks.map.route.objects import load_objects

# Categories of objects.json that are gathering nodes (GatherItem.spawners are among their spawners)
GATHER_CATEGORIES = ('stone', 'ore', 'fruit', 'herb', 'crop', 'tree', 'flower', 'fibre')


@dataclass(frozen=True)
class RouteTarget:
    # (x, z) world metres
    position: tuple
    # Category of the object (objects.json), e.g. 'ore', 'chest', 'kibo', 'boss'
    kind: str
    # Object id in worldmap_<scene>, 0 for a point that is not an object
    object_id: int
    spawner: int
    plane: int
    # World y in metres
    height: float = 0.
    # MapRegion id, 0 if none
    region: int = 0
    # common_item id of the selected GatherItem this node yields, 0 if not selected by item
    item_id: int = 0
    # objects.json ref: enemy group, KiboSpecies, KiboEgg or marker id
    ref: int = 0
    # Respawn rule of the spawner (spawnerReborn), '' if it does not come back
    reborn: str = ''
    # Story condition for the object to exist (appearCond), '' if none
    appear: str = ''

    @property
    def key(self):
        """Identity across runs, used by RouteRecord"""
        return f'{self.plane}:{self.object_id}' if self.object_id else \
            f'{self.plane}:{self.position[0]:.0f},{self.position[1]:.0f}'


def _ids(values, cls=None):
    """Keywords, ids or texts -> set of ids"""
    out = set()
    for value in values or ():
        if cls is not None and not isinstance(value, int):
            value = cls.find(value)
        out.add(int(getattr(value, 'id', value)))
    return out


def _target(objects, category, row, **kwargs):
    x, z, y, ident, spawner, region, ref = row
    return RouteTarget(position=(x, z), kind=category, object_id=ident, spawner=spawner, plane=objects.plane,
                       height=y, region=region, ref=ref, reborn=objects.reborn.get(spawner, ''),
                       appear=objects.appear.get(ident, ''), **kwargs)


def select_targets(plane, items: Iterable = (), item_categories: Iterable = (), categories: Iterable = (),
                   species: Iterable = (), bosses: Iterable = (), regions: Optional[Iterable] = None,
                   conditional: bool = True):
    """
    Objects of a plane to visit. A node selected by several items is one target.

    Args:
        plane: MapPlane keyword or id
        items: GatherItem keywords, ids or names: the nodes that yield them
        item_categories: GatherCategory keywords, ids or names (浆果, 药材, 花卉, 食材, 建材): all their items
        categories: Object categories of objects.json, e.g. 'chest', 'astraxiom', 'kibo_egg', 'wumi'
        species: KiboSpecies keywords, ids or names: their wild placements (category 'kibo')
        bosses: WorldBoss keywords, ids or names: the boss objects
        regions: MapRegion keywords or ids to keep, None for all
        conditional: False to drop objects that only appear after a story condition (appearCond)

    Returns:
        list[RouteTarget]: In the order of objects.json
    """
    objects = load_objects(plane)
    selected = {}

    if items or item_categories:
        from tasks.gather.keywords import GatherCategory, GatherItem
        wanted = [GatherItem.find(i) for i in items]
        cats = _ids(item_categories, GatherCategory)
        wanted += [i for i in GatherItem.instances.values() if i.category in cats and i not in wanted]
        spawners = {}
        for item in wanted:
            for spawner in item.spawners:
                spawners.setdefault(spawner, item.item)
        for category in GATHER_CATEGORIES:
            for row in objects.rows(category):
                if row[4] in spawners:
                    selected.setdefault(row[3], _target(objects, category, row, item_id=spawners[row[4]]))
    for category in categories:
        for row in objects.rows(category):
            selected.setdefault(row[3], _target(objects, category, row))
    if species:
        from tasks.kibo.keywords import KiboSpecies
        wanted = _ids(species, KiboSpecies)
        for row in objects.rows('kibo'):
            if row[6] in wanted:
                selected.setdefault(row[3], _target(objects, 'kibo', row))
    if bosses:
        from tasks.world.keywords import WorldBoss
        for boss in (WorldBoss.find(b) for b in bosses):
            if boss.plane_id != objects.plane:
                continue
            # The boss object carries its enemy group, one group per boss
            found = next((row for row in objects.rows('boss') if row[6] == boss.enemy_group), None)
            if found is not None:
                selected.setdefault(found[3], _target(objects, 'boss', found))
            else:
                selected[-boss.id] = RouteTarget(position=boss.position, kind='boss', object_id=0, spawner=0,
                                                 plane=objects.plane, region=boss.region_id, ref=boss.enemy_group,
                                                 reborn=boss.reborn, appear=boss.appear)
    targets = list(selected.values())
    if regions is not None:
        keep = _ids(regions)
        targets = [t for t in targets if t.region in keep]
    if not conditional:
        targets = [t for t in targets if not t.appear]
    return targets
