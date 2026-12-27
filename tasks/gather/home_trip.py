"""
Gathering for the homestead: when it is short of something that grows or lies in the field, Gather fetches just that.

12-26 and 12-27 every round of HomeProduce called Gather for 云棉, which only grow in 弗利斯城邦. Gather did not know
what it was called for and gathered building materials in 新芽山谷 for 30 minutes each time.

So the general trip, for what the player chose in Gather.Targets, is made once a server day, and a call of the
homestead is a short trip (TRIP_SECONDS) for what it lacks. Gather.HomeNeeds says where to: nowhere, on the maps of
Gather.Planes, or on every map that has the item. An item gets one trip a day, and
a second one if the first brought less than half of it while as many nodes were left as it had taken.

config/<config>.gather.json:
    {"day": "2026-12-27", "general": true, "asked": false, "trips": {"5012": {"tries": 1, "again": false}},
     "told": [5012]}
"""
from alasio.logger import logger

from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from tasks.gather.needs import load_needs
from tasks.map.keywords import MapPlane
from tasks.map.route.target import select_targets

# Maps with nodes, minimap images and walk grids
GATHER_PLANES = (100000, 101000)
TRIP_SECONDS = 10 * 60
TRIPS = 2


def item_planes(item):
    """
    Returns:
        list[int]: The maps that have nodes of an item, the one with the most first
    """
    nodes = {plane: len(select_targets(plane, items=[item])) for plane in GATHER_PLANES}
    return sorted((plane for plane, count in nodes.items() if count), key=lambda plane: -nodes[plane])


class HomeTrips:
    """What was gathered today, and what the homestead called for"""

    def __init__(self, config):
        self.config = config
        self.file = ConfigFile(config, 'gather')
        # A trip may end after the reset
        self.day = server_day()

    def _load(self):
        data = self.file.load() if self.file.exists() else {}
        today = server_day()
        if data.get('day') != today:
            # A call of the evening before holds: the first trip of the day is for it, too
            return {'day': today, 'general': False, 'asked': bool(data.get('asked')), 'trips': {},
                    'told': []}
        return data

    def _set(self, **values):
        self.file.save({**self._load(), **values})

    @property
    def is_asked(self):
        return self._load()['asked']

    @property
    def is_general_done(self):
        return self._load()['general']

    def _setting(self, arg, default):
        return self.config.cross_get('Gather', 'Gather', arg, default=default)

    def planes(self, item):
        """
        Returns:
            list[int]: The maps a trip for this item may go to, by the player's settings
        """
        where = self._setting('HomeNeeds', 'chosen')
        if where == 'off':
            return []
        planes = item_planes(item)
        if where == 'all':
            return planes
        chosen = {MapPlane.find(name).id for name in self._setting('Planes', ())}
        return [plane for plane in planes if plane in chosen]

    def due(self):
        """
        Returns:
            dict[GatherItem, int]: What the homestead lacks and a trip may still fetch today
        """
        if self.config.is_template_config:
            return {}
        trips = self._load()['trips']
        out = {}
        for item, amount in load_needs(self.config.config_name).items():
            trip = trips.get(str(item.id))
            if (trip is None or trip['again'] and trip['tries'] < TRIPS) and self.planes(item):
                out[item] = amount
        return out

    def ask(self):
        """
        The homestead is short of something.

        Returns:
            bool: If a trip can fetch any of it
        """
        if self.config.cross_get('Gather', 'Scheduler', 'Enable', default=False):
            self._tell_elsewhere()
        if not self.due():
            return False
        self._set(asked=True)
        return True

    def _tell_elsewhere(self):
        """
        Once a day for each item that only lies on maps the player did not choose
        """
        if self.config.is_template_config or self._setting('HomeNeeds', 'chosen') != 'chosen':
            return
        told = self._load().get('told', [])
        for item in load_needs(self.config.config_name):
            maps = item_planes(item)
            if item.id in told or not maps or self.planes(item):
                continue
            told.append(item.id)
            self._set(told=told)
            where = '、'.join(MapPlane.find(plane).cn for plane in maps)
            logger.info(f'家园缺{item.cn}，只在{where}有，「大地图采集」的「地图」没有选那里，所以不去。'
                        f'想让它去采，把「家园缺料时去采」改成「有这种材料的地图都去」 / '
                        f'The homestead lacks {item.cn}, found only on {where}, which is not chosen under "Maps" of '
                        f'Open-World Gathering: no trip. "Gather what the homestead lacks" set to "On every map that '
                        f'has it" fetches it')

    def answered(self):
        self._set(asked=False)

    def general_done(self):
        """The general trip that began when this object was made"""
        if server_day() == self.day:
            self._set(general=True)

    def made(self, item, amount, got, taken, left):
        """
        Args:
            item (GatherItem):
            amount (int): What the homestead lacked
            got (int): What the toasts of the trip add up to
            taken (int): Nodes taken
            left (int): Nodes that are still there
        """
        trips = self._load()['trips']
        tries = trips.get(str(item.id), {}).get('tries', 0) + 1
        trips[str(item.id)] = {'tries': tries, 'again': got * 2 < amount and 0 < taken <= left}
        self._set(trips=trips)
