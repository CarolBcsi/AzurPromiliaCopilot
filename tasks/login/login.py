from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.login.asset import LOGIN_AGE_RATING, LOGIN_START
from module.exception import GameNotRunningError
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
        From the launch of the game to the world HUD

        Pages:
            in: Any page after the game process started
            out: page_main

        Raises:
            GameNotRunningError: If the game died during login
        """
        logger.hr('App login')
        app_timer = Timer(8).start()
        # The start label fades in and out on the title page, click the fixed
        # position when the title page itself has been there for a while
        title_timer = Timer(12, count=20)
        # The rewards of the day pop up a moment after the world HUD shows
        main_timer = Timer(3, count=6)
        self.device.stuck_record_clear()
        for _ in self.loop(skip_first=False):
            # Launching, downloading resources and entering the world can all be slow
            self.device.stuck_record_add('LOGIN_LOADING')

            # End
            if self.is_in_main():
                if not main_timer.started():
                    main_timer.start()
                if main_timer.reached():
                    logger.info('Login to main confirm')
                    break
            else:
                main_timer.clear()

            # Watch if game alive
            if app_timer.reached():
                if not self.device.app_is_running():
                    logger.error('Game died during launch')
                    raise GameNotRunningError('Game not running')
                app_timer.reset()

            # Title page
            if self.appear_then_click(LOGIN_START, interval=5):
                title_timer.clear()
                continue
            if self.appear(LOGIN_AGE_RATING):
                if not title_timer.started():
                    title_timer.start()
                if title_timer.reached():
                    logger.info('Title page without start label, click start anyway')
                    self.device.click(LOGIN_START)
                    title_timer.reset()
                    continue
            else:
                title_timer.clear()

            # Popups after login: rewards of the day, sign-in
            if self.ui_additional():
                continue
            # A dialog before the world is about going on: download the update, retry the connection
            if self.handle_popup_confirm():
                continue

        return True

    @alasio_task('RestartGame')
    def restart_game(self):
        self.app_restart()
        # The game day starts at 04:00, restart then to pick up the rewards of the new day
        self.config.task_delay(server_update='04:00')

    @alasio_task('RestartDevice')
    def restart_device(self):
        logger.info('Reconnect device')
        self.device.adb_reconnect()
        self.config.task_delay(server_update='04:00')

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
