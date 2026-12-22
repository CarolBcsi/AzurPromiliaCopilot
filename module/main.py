from alasio.base.scheduler.scheduler import SchedulerError
from alasio.base.state import TaskState
from alasio.base.timer import getnow
from alasio.logger import logger

from module.config._index.task_entry import TaskEntryGenerated

# Areas blacked out on the screenshots of error logs, (x1, y1, x2, y2) at 1280x720.
# Users attach log/error/<time>_<config>.zip to bug reports, the screenshots must not tell who the player is.
PRIVACY_AREAS = (
    # UID:xxxxxxxxxxx at the bottom left of every page, at the same place whatever the latency on its left
    (98, 690, 244, 720),
    # Nickname of the player in the main menu
    (116, 40, 396, 86),
    # Nickname in the damage row of the combat HUD, "1P <nickname> <damage>"
    (16, 276, 256, 310),
    # Names under the three team cards of 单人挑战, the setup page of commissions:
    # the protagonist carries the nickname, in whichever slot it is
    (650, 552, 1175, 590),
    # Kibo duel: the name plate of the prep page, the name pill of the loading and first-kibo screens,
    # the name over the HP bar of the duel
    (30, 655, 270, 697),
    (0, 108, 160, 142),
    (170, 8, 330, 36),
)


def privacy_mask(image):
    """
    Args:
        image (np.ndarray): Screenshot

    Returns:
        np.ndarray: A copy with the UID and the nickname blacked out
    """
    image = image.copy()
    for x1, y1, x2, y2 in PRIVACY_AREAS:
        image[y1:y2, x1:x2] = 0
    return image


class _RestartCalled(Exception):
    """A task run before the wait for the next task called a restart, args[0] is its name"""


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
        from module.device.device import create_device
        return create_device(DeviceConfig.from_config(self.config))

    # Tools that never touch the game device and must work even before an emulator
    # or CloudWeb session is connected.
    NO_DEVICE_TASKS = frozenset({'CloudLogin', 'PresetApply'})

    def CloudLogin(self):
        """Run CloudLogin without instantiating the ADB/Cloud game device first."""
        from tasks.tool.cloud_login import CloudLogin
        CloudLogin(config=self.config).run()

    def PresetApply(self):
        """Run PresetApply without instantiating the ADB/Cloud game device."""
        from tasks.tool.preset import PresetApply
        PresetApply(config=self.config).run()

    def ExploreReset(self):
        """Run ExploreReset offline when Action == 'reset_offline', or with device for live panel audit."""
        from tasks.explore.reset import ExploreReset
        action = self.config.cross_get('ExploreReset', 'ExploreReset', 'Action', default='calibrate_and_reset')
        device = None if action == 'reset_offline' else self.device
        ExploreReset(config=self.config, device=device).run()

    def run(self):
        """The loop of the scheduler, the log folder is tidied up before it"""
        from module.base.frames import tidy
        tidy()
        super().run()

    def _is_no_device_run(self, task=None):
        target = task if task is not None else (self.config.task if getattr(self.config, 'single_task', False) else '')
        if target in self.NO_DEVICE_TASKS:
            return True
        if target == 'ExploreReset':
            return self.config.cross_get('ExploreReset', 'ExploreReset', 'Action', default='') == 'reset_offline'
        return False

    def _on_task_switch(self, task):
        if self._is_no_device_run(task) and 'device' not in self.__dict__:
            TaskState.reset_all_subclasses()
            self._send_scheduler_running(task)
            return
        super()._on_task_switch(task)

    def _on_idle(self):
        if self._is_no_device_run(None) and 'device' not in self.__dict__:
            TaskState.reset_all_subclasses()
            self._send_scheduler_running(None)
            return
        super()._on_idle()

    def _skip_first_tasks(self, pending_tasks, next_task):
        """
        Restart tasks that are already due when the scheduler starts are not run, the game is
        taken as the user left it. Differences from upstream:

        - They are delayed to the daily reset of the game at 04:00, not to the 00:00 of the
          static scheduler: the restart at the reset is what picks up the rewards of the new day.
        - A restart that is not due yet when the scheduler starts is a planned one and runs at
          its time. Upstream skips it too, and spins until then if it is the next task.
        - The skip only applies to the first task. When the first task is not a restart, a restart
          called later (game stuck, game not running) runs; upstream would skip that one too, because
          its set of tasks to skip is only cleared after a task has run.
        - When the game is not running there is nothing to take as the user left it: the restart runs.
        """
        if next_task.TaskName not in self.skip_first_tasks:
            self.skip_first_tasks.clear()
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
        if not self._game_running():
            logger.info(f'Game is not running, run {restart_tasks} instead of skipping them')
            self.skip_first_tasks.clear()
            return False

        logger.info(f'Skip first tasks: {restart_tasks}')
        with self.config.batch_set():
            for name in restart_tasks:
                self.config.task_delay(server_update='04:00', task=name)
        for name in restart_tasks:
            self.skip_first_tasks.discard(name)
        return True

    def _game_running(self):
        """
        Returns:
            bool: If the game process is running, True when it cannot be told
        """
        try:
            return self.device.app_is_running()
        except Exception as e:
            logger.warning(f'Cannot tell if the game is running: {e}')
            return True

    def _restart_due(self):
        """
        Returns:
            str: Name of a restart task that is due now, '' if none
        """
        now = getnow()
        for name in ('RestartDevice', 'RestartGame'):
            next_run = self.config.cross_get(name, 'Scheduler', 'NextRun')
            if next_run is not None and next_run <= now:
                return name
        return ''

    def _wait_future(self, task, future):
        """
        Before waiting for the next task, upstream runs the WhenTaskQueueEmpty task (GotoMain). When
        that finds the game stuck or not running it calls a restart, but upstream starts watching the
        config only after it, so the restart waited for the next task, hours later. Stop the wait
        instead: the scheduler then picks the restart.
        """
        self._waiting = True
        try:
            return super()._wait_future(task, future)
        except _RestartCalled as e:
            logger.info(f'{e.args[0]} was called before the wait for `{task}`, run it first')
            return False
        finally:
            self._waiting = False

    def _run_task(self, task):
        success = super()._run_task(task)
        if not success and getattr(self, '_waiting', False):
            restart = self._restart_due()
            if restart:
                raise _RestartCalled(restart)
        return success

    def _save_error_log(self):
        """
        Upstream writes the last screenshots into the error zip, mask them before
        """
        if 'device' not in self.__dict__:
            return
        for data in self.device.screenshot_deque:
            data['image'] = privacy_mask(data['image'])
        super()._save_error_log()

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
