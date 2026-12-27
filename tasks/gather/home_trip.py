"""
Gathering for the homestead: when it is short of something that grows or lies in the field, Gather fetches just that.

12-26 and 12-27 every round of HomeProduce called Gather for 云棉, which only grow in 弗利斯城邦. Gather did not know
what it was called for and gathered building materials in 新芽山谷 for 30 minutes each time.

So the general trip, for what the player chose in Gather.Targets, is made once a server day, and a call of the
homestead is a short trip (TRIP_SECONDS) for what it lacks, on the maps that have it. An item gets one trip a day, and
a second one if the first brought less than half of it while as many nodes were left as it had taken.

config/<config>.gather.json:
    {"day": "2026-12-27", "general": true, "asked": false, "trips": {"5012": {"tries": 1, "again": false}}}
"""
from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from tasks.gather.needs import load_needs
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
            return {'day': today, 'general': False, 'asked': bool(data.get('asked')), 'trips': {}}
        return data

    def _set(self, **values):
        self.file.save({**self._load(), **values})

    @property
    def is_asked(self):
        return self._load()['asked']

    @property
    def is_general_done(self):
        return self._load()['general']

    def due(self):
        """
        Returns:
            dict[GatherItem, int]: What the homestead lacks and a trip may still fetch today, {} if the player
                switched these trips off
        """
        if self.config.is_template_config or not self.config.cross_get('Gather', 'Gather', 'HomeNeeds', default=True):
            return {}
        trips = self._load()['trips']
        out = {}
        for item, amount in load_needs(self.config.config_name).items():
            trip = trips.get(str(item.id))
            if (trip is None or trip['again'] and trip['tries'] < TRIPS) and item_planes(item):
                out[item] = amount
        return out

    def ask(self):
        """
        The homestead is short of something.

        Returns:
            bool: If a trip can fetch any of it
        """
        if not self.due():
            return False
        self._set(asked=True)
        return True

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
