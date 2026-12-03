"""
What 星临图志 (the kibo codex) showed last: config/<config name>.codex.json, next to the route record.

KiboCodex writes it after reading every page; the hatchery adds a species when its showcase says
「该奇波图鉴已解锁」, so the record stays right between two reads. The egg shop, the hatchery and the kibo hunt
ask it which species the account still lacks.

    record = CodexRecord.for_config(self.config.config_name)
    if record.known and record.is_missing(500261):
        ...
"""
import json
import os
import time

from alasio.ext import env

from tasks.codex.keywords import CodexEntry


class CodexRecord:
    def __init__(self, file):
        self.file = file
        # KiboSpecies ids of the cards that show their kibo
        self.collected = set()
        # Unix time of the last full read, 0 if never read
        self.time = 0
        if os.path.exists(file):
            with open(file, encoding='utf-8') as f:
                data = json.load(f)
            self.collected = {int(k) for k in data.get('collected', [])}
            self.time = data.get('time', 0)

    @classmethod
    def for_config(cls, config_name):
        return cls(os.path.join(str(env.PROJECT_ROOT), 'config', f'{config_name}.codex.json'))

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
        os.makedirs(os.path.dirname(self.file) or '.', exist_ok=True)
        temp = self.file + '.tmp'
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'time': self.time, 'collected': sorted(self.collected)}, f,
                      separators=(',', ':'))
        os.replace(temp, self.file)


def _id(species):
    return int(getattr(species, 'species', None) or getattr(species, 'id', species))
