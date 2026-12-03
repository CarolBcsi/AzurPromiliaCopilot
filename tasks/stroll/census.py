"""
What a sweep saw on the way, for the other tasks: config/<config name>.census.json (ConfigFile 'census').

Per map, rows [kind, x, z, first seen, last seen, times seen]; a sighting within CENSUS_MERGE metres of a row of its
kind is that row again. Kinds:
- 'chest': a closed field chest by the chest indicator of the world HUD (tasks/chest/indicator.py), where it was
  estimated from the distance under the indicator and its bearing on screen. Random chests are placed by the server,
  they are in no table: this is where the Chest task can look for them (the weekly 开启10个野外随机宝箱).

    census = Census(ConfigFile(self.config, 'census'))
    census.add(100000, 'chest', (x, z))
    census.save()
    rows = census.rows(100000, 'chest', since=time.time() - 86400)
"""
import math
import time

# Metres within which a sighting is the row already there
CENSUS_MERGE = 8.


class Census:
    def __init__(self, file):
        """
        Args:
            file (ConfigFile): config/<config>.census.json
        """
        self.file = file
        data = file.load() if file.exists() else {}
        # Plane id -> rows [kind, x, z, first, last, count]
        self.planes = {int(k): v for k, v in data.get('planes', {}).items()}

    def add(self, plane, kind, position, now=None):
        """
        A sighting of a kind at a position.

        Returns:
            bool: If it is a new row
        """
        now = int(time.time() if now is None else now)
        rows = self.planes.setdefault(int(plane), [])
        for row in rows:
            if row[0] == kind and math.hypot(row[1] - position[0], row[2] - position[1]) <= CENSUS_MERGE:
                # The mean of the sightings, the estimate is off by a few metres each time
                count = row[5]
                row[1] = round((row[1] * count + position[0]) / (count + 1), 1)
                row[2] = round((row[2] * count + position[1]) / (count + 1), 1)
                row[4] = now
                row[5] = count + 1
                return False
        rows.append([kind, round(position[0], 1), round(position[1], 1), now, now, 1])
        return True

    def rows(self, plane, kind=None, since=0):
        """
        Returns:
            list[list]: Rows of a map, of a kind if given, last seen since `since`
        """
        return [row for row in self.planes.get(int(plane), [])
                if (kind is None or row[0] == kind) and row[4] >= since]

    def save(self):
        self.file.save({'planes': {str(k): v for k, v in sorted(self.planes.items())}})
