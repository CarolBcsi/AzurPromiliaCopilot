"""
Gathering in the open world (采集): the nodes of the chosen items on the chosen maps, along routes from the
teleport landings, once a day after the 04:00 respawn.

The nodes come from the game data (tasks/gather/keywords GatherItem, assets/map/<plane>/objects.json), the
route from tasks/map/route, the walk and the teleports from tasks/map/world. At a node the HUD shows the
interaction 采集; using it takes the node (hand-picked plants at once, ore, stone and wood after a few swings).
"""
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.gather.interact import GatherInteract
from tasks.gather.keywords import GatherCategory, GatherItem
from tasks.map.keywords import MapPlane
from tasks.map.route.planner import plan_route
from tasks.map.route.record import RouteRecord
from tasks.map.route.target import select_targets
from tasks.map.world.world import World

# Maps with nodes, minimap images and walk grids
GATHER_PLANES = (100000, 101000)
# English names of the 采集物 tabs, the client has no English texts
CATEGORY_EN = {1: 'Berries', 2: 'Herbs', 3: 'Flowers', 4: 'Ingredients', 5: 'Building materials'}


def gather_options():
    """
    Options of Gather.Targets: the five tabs of 采集物, then the items tab by tab

    Returns:
        list[GatherCategory | GatherItem]:
    """
    categories = sorted(GatherCategory.instances.values(), key=lambda c: c.id)
    items = sorted(GatherItem.instances.values(), key=lambda i: (i.category, i.id))
    return categories + items


def gather_selection(names):
    """
    Args:
        names (iterable[str]): Options of Gather.Targets, e.g. 'GatherCategory_5', 'GatherItem_5006'

    Returns:
        tuple[list[GatherItem], list[GatherCategory]]:
    """
    items, categories = [], []
    for name in names:
        if name.startswith('GatherCategory_'):
            categories.append(GatherCategory.find(name))
        elif name.startswith('GatherItem_'):
            items.append(GatherItem.find(name))
    return items, categories


def leg_value(leg):
    """Targets per minute of a leg, a run with a time limit starts with the best ones"""
    minutes = (leg.length / 6 + len(leg.targets) * 6 + 10) / 60
    return len(leg.targets) / max(minutes, 1e-6)


class Gather(World, GatherInteract):
    def gather_stop(self, stop):
        """
        At a node: use its 采集 interaction.

        Returns:
            str: 'done', 'failed' if nothing to gather showed up, 'skip'
        """
        return self.gather_interact(stop)

    def gather_plane(self, plane, items, categories, record, deadline):
        targets = select_targets(plane, items=items, item_categories=categories)
        available = record.filter(targets)
        logger.attr('GatherTargets', f'{MapPlane.find(plane).cn}: {len(available)} of {len(targets)}')
        if not available:
            return None
        if not self.bigmap_plane_set(plane):
            logger.warning(f'Gather: {MapPlane.find(plane).cn} is not reachable yet')
            return None
        plan = plan_route(available, self.world_teleports(plane), plane=plane)
        plan.legs.sort(key=leg_value, reverse=True)
        return self.route_run(plan, self.gather_stop, record=record, deadline=deadline)

    @alasio_task('Gather')
    def run(self):
        items, categories = gather_selection(self.config.Gather.Targets)
        if not items and not categories:
            logger.warning('Gather: nothing chosen')
            self.config.task_delay(server_update=True)
            return
        record = RouteRecord.for_config(self.config.config_name)
        deadline = time.time() + self.config.Gather.TimeLimit * 60
        for name in self.config.Gather.Planes:
            plane = MapPlane.find(name)
            if plane.id not in GATHER_PLANES:
                continue
            run = self.gather_plane(plane.id, items, categories, record, deadline)
            if run is not None and run.aborted == 'time':
                break
        self.ui_goto_main()
        self.config.task_delay(server_update=True)
