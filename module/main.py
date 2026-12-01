from alasio.base.scheduler.scheduler import SchedulerError
from alasio.logger import logger

from module.config._index.task_entry import TaskEntryGenerated


class Scheduler(TaskEntryGenerated):
    """
    The scheduler of a config: it picks the next task from the config, waits
    for its time and runs the task entry generated from @alasio_task().
    """

    def create_config(self):
        from module.config.config import Config
        return Config(self.config_name)

    def create_device(self):
        from module.device.config import DeviceConfig
        from module.device.device import Device
        return Device(DeviceConfig.from_config(self.config))

    def _skip_first_tasks(self, pending_tasks, next_task):
        """
        Restart tasks that are already due when the scheduler starts are not run, the game is
        taken as the user left it. Two differences from upstream:

        - They are delayed to the daily reset of the game at 04:00, not to the 00:00 of the
          static scheduler: the restart at the reset is what picks up the rewards of the new day.
        - A restart that is not due yet when the scheduler starts is a planned one and runs at
          its time. Upstream skips it too, and spins until then if it is the next task.
        """
        if next_task.TaskName not in self.skip_first_tasks:
            return False

        restart_tasks = []
        for task in pending_tasks:
            if task.TaskName in self.skip_first_tasks:
                restart_tasks.append(task.TaskName)
            else:
                break
        if not restart_tasks:
            self.skip_first_tasks.clear()
            return False

        logger.info(f'Skip first tasks: {restart_tasks}')
        with self.config.batch_set():
            for name in restart_tasks:
                self.config.task_delay(server_update='04:00', task=name)
        for name in restart_tasks:
            self.skip_first_tasks.discard(name)
        return True

    def _task_loop(self):
        try:
            return super()._task_loop()
        except SchedulerError:
            # The scheduler is going to stop and wait for the user, tell them
            self.notify_error()
            raise

    def notify_error(self):
        try:
            from module.notify import handle_notify
            task = self.config.task or 'Scheduler'
            handle_notify(
                self.config.Error.OnePushConfig,
                title=f'APC <{self.config_name}> crashed',
                content=f'<{self.config_name}> stopped at task {task}, please check the log',
            )
        except Exception as e:
            logger.exception(e)
