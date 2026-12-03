"""
Teleports this account cannot use yet, remembered between runs: config/<config name>.teleports.json, next to the
route record.

The big map shows a teleport that is not activated as 追踪, or does not draw it at all (fog of war, a map that is
not on the world map yet); BigMap.teleport() then puts it into teleport_locked. The record keeps them until the
next daily reset, the player may activate nodes while playing; one that worked since is dropped at once.

    record = TeleportRecord.for_config(self.config.config_name)
    self.teleport_locked |= record.teleports()
    ...
    record.update(self.teleport_locked)
    record.save()
"""
import time

from module.config.config_file import ConfigFile
from tasks.map.keywords import Teleport
from tasks.map.route.record import next_daily_reset


class TeleportRecord:
    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        # Teleport id -> unix time until which it counts as locked
        self.locked = {int(k): v for k, v in file.load().get('locked', {}).items()}

    @classmethod
    def for_config(cls, config):
        """
        Args:
            config (Config | str): The config or its name
        """
        return cls(ConfigFile(config, 'teleports'))

    def teleports(self, now=None):
        """
        Returns:
            set[Teleport]: The teleports found locked that have not been checked again since the daily reset
        """
        now = time.time() if now is None else now
        return {Teleport.instances[k] for k, until in self.locked.items() if until > now and k in Teleport.instances}

    def update(self, locked, now=None):
        """
        Args:
            locked (iterable[Teleport]): Teleports locked now, BigMap.teleport_locked
            now (float):
        """
        now = time.time() if now is None else now
        ids = {t.id for t in locked}
        self.locked = {k: until for k, until in self.locked.items() if k in ids and until > now}
        for ident in ids:
            self.locked.setdefault(ident, int(next_daily_reset(now)))

    def save(self):
        self.file.save({'locked': {str(k): v for k, v in sorted(self.locked.items())}})
