"""
The eggs in the rows of the hatcheries: config/<config>.hatch_rows.json. An egg in a slot of another hatchery looks free
in the grid, only a tap on it tells, 2.5 s each. HomeHatch starts the first free egg of a kind, so the eggs in the slots
are the first of their kind, and every hatchery tapped them again (JP 12-26: 22 taps in one visit, a minute).

It only sets the order of the taps: with a record that is wrong (the player filled the rows, a building was placed and
the numbers moved) an egg is tapped for nothing, or started a little later than its rank.
"""
import time

from module.config.config_file import ConfigFile

# Hours the rows of a hatchery count that was not visited since. Four eggs take 14 hours
ROWS_HOURS = 48


class HatchRows:
    """
    {'rows': {NO.x of the hatchery: {'time': unix, 'eggs': [[KiboEgg id, ...], ...]}}}, an egg by all the eggs its label
    can be, the one that hatches first is the first
    """

    def __init__(self, file=None):
        """
        Args:
            file (ConfigFile | None): None to keep nothing, for the template config
        """
        self.file = file
        data = file.load() if file is not None and file.exists() else {}
        self.rows = {int(number): row for number, row in (data.get('rows') or {}).items()}

    @classmethod
    def for_config(cls, config):
        return cls(None if config.is_template_config else ConfigFile(config, 'hatch_rows'))

    def others(self, number, now=None):
        """
        Args:
            number (int): NO.x of the hatchery on screen, 0 if not known

        Returns:
            list[list[int]]: The eggs in the rows of all other hatcheries
        """
        now = time.time() if now is None else now
        return [list(eggs) for other, row in self.rows.items() if other != number
                and 0 <= now - row['time'] < ROWS_HOURS * 3600 for eggs in row['eggs']]

    def left(self, number, used, started, now=None):
        """
        Args:
            number (int): NO.x of the hatchery, 0 if not known: then nothing is noted
            used (int): Rows in use of before this visit, the last ones of those recorded: the first ones hatched
            started (list[list[int]]): The eggs that were started, in this order
        """
        if not number:
            return
        eggs = self.rows.get(number, {}).get('eggs', [])
        self.rows[number] = {'time': int(time.time() if now is None else now),
                             'eggs': (eggs[-used:] if used else []) + started}
        if self.file is not None:
            self.file.save({'rows': self.rows})
