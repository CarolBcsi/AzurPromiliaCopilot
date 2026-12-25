"""
What 星临图志 (the kibo codex) showed last: config/<config name>.codex.json, next to the route record.

KiboCodex writes it after reading every page; the hatchery adds a species when its showcase says
「该奇波图鉴已解锁」, so the record stays right between two reads. The egg shop, the hatchery and the kibo hunt
ask it which species the account still lacks.

    record = CodexRecord.for_config(self.config)
    if record.known and record.is_missing(500261):
        ...
"""
import time

from module.config.config_file import ConfigFile
from tasks.codex.keywords import CodexEntry


class CodexRecord:
    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        data = file.load()
        # KiboSpecies ids of the cards that show their kibo
        self.collected = {int(k) for k in data.get('collected', [])}
        # Unix time of the last full read, 0 if never read
        self.time = data.get('time', 0)
        # KiboSpecies ids of the cards seen by the read just made, None for what the file told
        self.read = None

    @classmethod
    def for_config(cls, config):
        """
        Args:
            config (Config | str): The config or its name
        """
        return cls(ConfigFile(config, 'codex'))

    @property
    def known(self):
        """If the codex was read at least once"""
        return self.time > 0

    def age(self, now=None):
        """
        Returns:
            float: Seconds since the last full read, inf if never read
        """
        if not self.known:
            return float('inf')
        return (time.time() if now is None else now) - self.time

    def has(self, species):
        """
        Args:
            species (int | KiboSpecies | CodexEntry):
        """
        return _id(species) in self.collected

    def is_missing(self, species):
        """
        Returns:
            bool: If the species has a card in the codex that does not show its kibo yet.
                False when the codex was never read or the species has no card.
        """
        ident = _id(species)
        return self.known and ident in CodexEntry.instances and ident not in self.collected

    def missing(self):
        """
        Returns:
            list[CodexEntry]: Cards without their kibo, in the order of the codex, [] if never read
        """
        if not self.known:
            return []
        return [e for e in CodexEntry.ordered() if e.species not in self.collected]

    def update(self, collected, now=None):
        """
        A full read of the codex.

        Args:
            collected (iterable[int]): KiboSpecies ids of the cards that show their kibo
        """
        self.collected = {int(s) for s in collected}
        self.time = int(time.time() if now is None else now)

    def add(self, species):
        """
        A new kibo between two reads, e.g. a hatched one whose showcase says 该奇波图鉴已解锁.

        Returns:
            bool: If it was not in the record yet
        """
        ident = _id(species)
        if ident in self.collected or ident not in CodexEntry.instances:
            return False
        self.collected.add(ident)
        return True

    def save(self):
        self.file.save({'time': self.time, 'collected': sorted(self.collected)})


def _id(species):
    return int(getattr(species, 'species', None) or getattr(species, 'id', species))
