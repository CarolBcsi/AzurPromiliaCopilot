"""
The eggs in the rows of the hatcheries: config/<config>.hatch_rows.json. An egg in a slot of another hatchery looks free
in the grid, only a tap on it tells, 2.5 s each. HomeHatch starts the first free egg of a kind, so the eggs in the slots
are the first of their kind, and every hatchery tapped them again (JP 12-26: 22 taps in one visit, a minute).

It only sets the order of the taps: with a record that is wrong (the player filled the rows, a building was placed and
the numbers moved) an egg is tapped for nothing, or started a little later than its rank.

It also knows the eggs the shop bought, until they are hatched: no second one for the same species before
(tasks/shop/missing_eggs.py).
"""
import time

from alasio.logger import logger

from module.base.server_day import server_date
from module.config.config_file import ConfigFile

# Hours the rows of a hatchery count that was not visited since. Four eggs take 14 hours
ROWS_HOURS = 48
# Hours from the start of a bought egg until its kibo is taken: 14 in the last row, and the time to the next visit
HATCH_HOURS = 24
# Days a bought egg that was not seen to start is waited for. The best eggs start first, so the player took it out
BOUGHT_DAYS = 7


class HatchRows:
    """
    {'rows': {NO.x of the hatchery: {'time': unix, 'eggs': [[KiboEgg id, ...], ...]}}}, an egg by all the eggs its label
    can be, the one that hatches first is the first.
    'bought': [{'egg': KiboEgg id, 'time': unix, 'started': unix or 0}, ...]
    """

    def __init__(self, file=None):
        """
        Args:
            file (ConfigFile | None): None to keep nothing, for the template config
        """
        self.file = file
        data = file.load() if file is not None and file.exists() else {}
        self.rows = {int(number): row for number, row in (data.get('rows') or {}).items()}
        self.shop = list(data.get('bought') or ())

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
        self.save()

    def save(self):
        if self.file is not None:
            self.file.save({'rows': self.rows, 'bought': self.shop})

    def bought(self, egg, now=None):
        """
        Args:
            egg (int): KiboEgg id of an egg the shop sold
        """
        now = int(time.time() if now is None else now)
        self.shop = [row for row in self.shop if now - row['time'] < BOUGHT_DAYS * 86400]
        self.shop.append({'egg': egg, 'time': now, 'started': 0})
        self.save()

    def start(self, eggs, now=None):
        """
        Args:
            eggs (list[int]): What an egg that was started can be
        """
        row = next((row for row in self.shop if row['egg'] in eggs and not row['started']), None)
        if row is not None:
            row['started'] = int(time.time() if now is None else now)
            self.save()

    def bag_empty(self, now=None):
        """
        No egg the hatchery would start is left in the bag: the bought ones are not there any more either, but for the
        one of today, it may be one the hatchery does not recognise.
        """
        today = server_date(now)
        gone = [row for row in self.shop if not row['started'] and server_date(row['time']) != today]
        if gone:
            logger.warning(f'商店买的蛋不在背包里了，也没见它开始孵化 / '
                           f'Eggs of the shop left the bag and were not seen to start: {[row["egg"] for row in gone]}')
            self.shop = [row for row in self.shop if row not in gone]
            self.save()

    def waiting(self, eggs, now=None):
        """
        Args:
            eggs (iterable[int]): KiboEgg ids

        Returns:
            bool: If one of them was bought today, or is not hatched yet: bought and not started, or in a row
        """
        eggs, now = set(eggs), time.time() if now is None else now
        for row in self.shop:
            if row['egg'] in eggs and (
                    server_date(row['time']) == server_date(now)
                    or 0 <= now - (row['started'] or row['time'])
                    < (HATCH_HOURS * 3600 if row['started'] else BOUGHT_DAYS * 86400)):
                return True
        return any(row and set(row) <= eggs for row in self.others(0, now=now))
