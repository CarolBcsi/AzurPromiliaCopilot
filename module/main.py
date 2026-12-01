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
