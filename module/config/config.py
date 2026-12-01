from alasio.base.servertime import ServerTime
from alasio.ext.cache import cached_property

from module.config._index.config_generated import ConfigGenerated


class Config(ConfigGenerated):
    @cached_property
    def servertime(self):
        """
        The CN server runs on UTC+8, the day resets at 04:00
        """
        return ServerTime(8)

    def init_task(self, task=None):
        # The scheduler caches every (task, 'Scheduler') group while it picks the next task,
        # and init_task() skips cached keys, so a task that starts without waiting would get
        # an unbound default `config.Scheduler`. Drop the cache to bind it properly.
        with self._lock:
            self._dict_group.pop((task or self.task, 'Scheduler'), None)
        super().init_task(task)
