from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.base.ui import UI


class Login(UI):
    def app_stop(self):
        logger.hr('App stop')
        self.device.app_stop()

    def app_start(self):
        logger.hr('App start')
        self.device.app_start()
        self.handle_app_login()

    def app_restart(self):
        logger.hr('App restart')
        self.device.app_stop()
        self.device.app_start()
        self.handle_app_login()

    def handle_app_login(self):
        """
        From the launch of the game to the main page
        """
        raise NotImplementedError

    @alasio_task('RestartGame')
    def restart_game(self):
        self.app_restart()
        self.config.task_delay(server_update=True)

    @alasio_task('RestartDevice')
    def restart_device(self):
        logger.info('Reconnect device')
        self.device.adb_reconnect()
        self.config.task_delay(server_update=True)

    @alasio_task('StopGame')
    def stop_game(self):
        self.app_stop()

    @alasio_task('StopDevice')
    def stop_device(self):
        # APC does not manage the emulator process, stopping the game is what it can do
        self.app_stop()

    @alasio_task('GotoMain')
    def goto_main(self):
        self.ui_goto_main()
