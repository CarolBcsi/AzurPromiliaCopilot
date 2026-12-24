from alasio.backend.worker.bridge import BackendBridge
from alasio.backend.worker.event import ConfigEvent
from alasio.base.servertime import ServerTime
from alasio.config.alasio.group_proxy import GroupProxy
from alasio.ext.cache import cached_property
from alasio.logger import logger

from module.config._index.config_generated import ConfigGenerated
from module.config.redirect import config_redirect


class Config(ConfigGenerated):
    # Configs whose moved groups were carried over in this process, see module/config/redirect.py
    _redirected = set()
    # module.turns.Turn of the open-ended task that runs now, set by the scheduler
    turn = None

    @cached_property
    def servertime(self):
        """
        The CN server runs on UTC+8, the day resets at 04:00
        """
        return ServerTime(8)

    def init_task(self, task=None):
        # Values of groups that moved to another task are carried over before the rows are read, once
        if not self._config_cached and self.config_name not in Config._redirected:
            Config._redirected.add(self.config_name)
            config_redirect(self)
        # Upstream init_task() skips keys already cached in _dict_group without binding a GroupProxy on self.
        # get_task_schedule() caches every (task, 'Scheduler') and sort_turns()/main.py call cross_get() on task
        # groups such as KiboCatch before init_task() runs; bind any already-cached groups of this task now.
        target = task or self.task
        if target and not self.is_template_config and (task is None or task == self.task):
            with self._lock:
                for group, group_ref in self.mod.iter_task_groups(target):
                    key = (group_ref.task, group)
                    obj = self._dict_group.get(key)
                    if obj is not None and type(self.__dict__.get(group)) is not GroupProxy:
                        if type(obj) is GroupProxy:
                            obj = obj._obj
                        setattr(self, group, GroupProxy(_obj=obj, _config=self, _task=group_ref.task, _group=group))
        super().init_task(task)

    def get_task_schedule(self):
        """
        As upstream, with the open-ended tasks that are due sorted by turn, see module/turns.py
        """
        from module.turns import sort_turns
        with self._lock:
            self.config_cache()
            for task, _ in self.mod.iter_task_scheduler_group():
                self._cross_get_group(task, 'Scheduler')
            pending_task, waiting_task = self.mod.get_task_schedule(
                self.config_name, dict_row=self._dict_row, dict_group=self._dict_group)
        pending_task = sort_turns(self, pending_task, turn=self.turn)
        backend = BackendBridge()
        if backend.inited:
            backend.send(ConfigEvent(t='TaskQueue', v={'pending': pending_task, 'waiting': waiting_task}))
        return pending_task, waiting_task

    def task_call(self, task, force_call=True):
        """
        A task that rests after failures is not called by other tasks, see module/pause.py. The player runs it earlier
        through the GUI, which writes its NextRun and does not come here.
        """
        from module.pause import RESTART_TASKS, PauseRecord
        if task not in RESTART_TASKS:
            entry = PauseRecord(self).get(task)
            if entry is not None and entry.is_active():
                logger.info(f'Task call: {task} (skipped, paused until {entry.until.astimezone()})')
                return False
        return super().task_call(task, force_call=force_call)
