"""
Teleports this account can use or cannot use yet, remembered between runs: config/<config name>.teleports.json,
next to the route record.

The big map shows a teleport that is not activated as 追踪, or does not draw it at all (fog of war, a map that is
not on the world map yet); BigMap.teleport() then puts it into teleport_locked. Locked teleports are kept until the
next daily reset (04:00 UTC+8), as the player may activate nodes while playing. Activated teleports never become
locked again and persist across daily resets so Explore skips re-checking them.

    record = TeleportRecord.for_config(self.config.config_name)
    self.teleport_locked |= record.teleports()
    self.teleports_activated |= record.activated_teleports()
    ...
    record.update(self.teleport_locked, self.teleports_activated)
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
        data = file.load()
        # Teleport id -> unix time until which it counts as locked
        self.locked = {int(k): v for k, v in data.get('locked', {}).items()}
        # Teleport ids known activated (never cleared at daily reset)
        self.activated = {int(k) for k in data.get('activated', ())}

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
        return {
            Teleport.instances[k]
            for k, until in self.locked.items()
            if until > now and k in Teleport.instances and k not in self.activated
        }

    def activated_teleports(self):
        """
        Returns:
            set[Teleport]: The teleports permanently recorded as activated
        """
        return {Teleport.instances[k] for k in self.activated if k in Teleport.instances}

    def update(self, locked, activated=None, now=None):
        """
        Args:
            locked (iterable[Teleport]): Teleports locked now, BigMap.teleport_locked
            activated (iterable[Teleport] | None): Teleports activated now, BigMap.teleports_activated;
                None keeps the existing activated set minus any newly locked ids
            now (float):
        """
        now = time.time() if now is None else now
        ids = {t.id for t in locked}
        if activated is not None:
            self.activated = (self.activated | {t.id for t in activated}) - ids
        else:
            self.activated -= ids
        self.locked = {
            k: until
            for k, until in self.locked.items()
            if k in ids and until > now and k not in self.activated
        }
        for ident in ids:
            if ident not in self.activated:
                self.locked.setdefault(ident, int(next_daily_reset(now)))

    def save(self):
        data = {'locked': {str(k): v for k, v in sorted(self.locked.items())}}
        if self.activated:
            data['activated'] = sorted(self.activated)
        self.file.save(data)
