"""
Where a special kibo was seen and not caught: kept over a failed task and a restart of the game, for the next task that
walks. One stays: seen 12-24 23:08 on a farming walk that ended as stuck, still there at 23:42 after the game was
started again, caught with one card.
"""
import math
import time

from module.config.config_file import ConfigFile

# Seconds a place counts. How long one stays is not known: hours are proven (12-20, 12-24), a day is what players tell
PLACE_SECONDS = 86400
# Tries at one kibo, the one that saw it included, and seconds between two of them
PLACE_TRIES = 3
PLACE_WAIT = 600
# Two places this close are one kibo, metres: it walks, and the marker's distance counts the height too
PLACE_METRES = 60.


class SpecialPlaces:
    """
    config/<config>.kibo_special.json: {'places': [{'plane', 'x', 'z', 'y', 'seen', 'tries', 'tried'}]}

    y: Height of the ground it stands on, None if that was not told

    seen, tried: Unix time it was seen last, and of the last try
    tries: Counted before each one, a try that ends in an error is one too
    """

    def __init__(self, file, readonly=False):
        self.file = file
        self.readonly = readonly
        data = file.load() if not readonly and file.exists() else {}
        self.places = list(data.get('places') or [])

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_special'), readonly=bool(getattr(config, 'is_template_config', False)))

    def near(self, plane, position, metres=PLACE_METRES):
        """
        Returns:
            list[dict]: The rows of a place
        """
        return [row for row in self.places
                if row['plane'] == plane and math.dist((row['x'], row['z']), position) <= metres]

    def add(self, plane, position, now=None, y=None):
        """
        One is seen here, now.

        Args:
            plane (int):
            position (tuple[float, float] | None): World (x, z)
            now (float): Unix time
            y (float | None): Height of the ground there, that of an earlier sighting stays if it is not known now

        Returns:
            dict | None: Its row, a new one has no try yet
        """
        if not plane or position is None:
            return None
        now = time.time() if now is None else now
        rows = [row for row in self.near(int(plane), position) if now - row['seen'] < PLACE_SECONDS]
        row = {'plane': int(plane), 'x': round(float(position[0]), 1), 'z': round(float(position[1]), 1),
               'y': next((r['y'] for r in rows if r.get('y') is not None), None) if y is None else round(float(y), 1),
               'seen': int(now), 'tries': max((r['tries'] for r in rows), default=0),
               'tried': max((r['tried'] for r in rows), default=0)}
        self.remove(row['plane'], position)
        self.places.append(row)
        return row

    @staticmethod
    def count(row, now=None):
        """A try begins"""
        row['tries'] += 1
        row['tried'] = int(time.time() if now is None else now)

    @staticmethod
    def last_try(row):
        """Out of reach, one more try is left at most: it may have come down"""
        row['tries'] = max(row['tries'], PLACE_TRIES - 1)

    def remove(self, plane, position):
        """It is caught or gone, or the player's settings end it"""
        near = self.near(plane, position)
        self.places = [row for row in self.places if row not in near]

    def due(self, now=None):
        """
        Returns:
            dict | None: The place to go back to, the one seen last
        """
        now = time.time() if now is None else now
        rows = [row for row in self.places if now - row['seen'] < PLACE_SECONDS and row['tries'] < PLACE_TRIES
                and now - row['tried'] >= PLACE_WAIT]
        return max(rows, key=lambda row: row['seen'], default=None)

    def save(self, now=None):
        if not self.readonly:
            now = time.time() if now is None else now
            self.file.save({'places': [row for row in self.places if now - row['seen'] < PLACE_SECONDS]})
