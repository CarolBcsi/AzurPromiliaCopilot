"""
Star-link catches of every species, config/<config name>.kibo_catch.json: how many of the LIMIT catches that pay
星识经验 are done (0 to 5), the same number the panel 星结奇波 of 探索度 asks for (it wants one).

The game shows the number in three places: the codex page of the species (tasks/codex/detail.py), the lock panel of
star-link mode (lock_progress) and the notice after a catch. The lock panel has no name beside it. The record keeps the
last one seen, so a route can leave out the species that need nothing. A species that is done is read once more on its
codex page (KiboCollect): a wrong number there would keep everybody away from it for good.

    record = KiboCatchRecord.for_config(self.config)
    if record.count(500128) == 0: ...      # None: never read
"""
import time

from module.config.config_file import ConfigFile
from tasks.kibo.progress import LIMIT


def first_catches(config, species):
    """
    Args:
        config (Config | str): The config or its name
        species (iterable[int]): KiboSpecies ids

    Returns:
        set[int]: Those never star-linked: by their number, or because the codex does not have them. One that is in the
            codex and whose number was never read is left out
    """
    from tasks.codex.record import CodexRecord
    record, codex = KiboCatchRecord.for_config(config), CodexRecord.for_config(config)
    counts = {s: record.count(s) for s in species}
    return {s for s, count in counts.items() if count == 0 or count is None and codex.known and not codex.has(s)}


class KiboCatchRecord:
    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        data = file.load()
        # KiboSpecies id -> catches, 0 to LIMIT
        self.counts = {int(k): int(v) for k, v in (data.get('counts') or {}).items()}
        # Species with all catches done whose codex page said so
        self.sure = {int(k) for k in data.get('sure') or ()}
        # Unix time of the last complete read of the codex pages, 0 if never
        self.time = data.get('time', 0)

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_catch'))

    def count(self, species):
        """
        Returns:
            int | None: Star-link catches of the species, None if never read
        """
        return self.counts.get(int(getattr(species, 'id', species)))

    def set(self, species, count, sure=False):
        """
        A number the game showed.

        Args:
            species (int | KiboSpecies):
            count (int):
            sure (bool): If name and number stood in one place, on the codex page: that counts more than what is
                written down, also if it is lower. The lock panel has no name, its number may be of a kibo beside it:
                a lower one is left out

        Returns:
            bool: If the number changed
        """
        ident = int(getattr(species, 'id', species))
        count = max(0, min(int(count), LIMIT))
        before = self.counts.get(ident, -1)
        if sure:
            (self.sure.add if count >= LIMIT else self.sure.discard)(ident)
        elif count < before:
            return False
        self.counts[ident] = count
        return count != before

    def caught(self, species):
        """
        A catch whose number was not read. It is never written down as the last one: nobody goes back to a species that
        is done, so that takes a number the game showed.

        Returns:
            bool: If the number changed
        """
        count = (self.count(species) or 0) + 1
        return count < LIMIT and self.set(species, count)

    def unsure(self):
        """
        Returns:
            set[int]: Species with all catches done that no codex page has confirmed. 0.4.29 to 0.4.31 wrote the 5 of
                another kibo for some
        """
        return {s for s, count in self.counts.items() if count >= LIMIT} - self.sure

    def finish_read(self, now=None):
        self.time = int(time.time() if now is None else now)

    def save(self):
        self.file.save({'time': self.time, 'counts': {str(k): v for k, v in sorted(self.counts.items())},
                        'sure': sorted(self.sure)})
