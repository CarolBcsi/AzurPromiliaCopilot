from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.login.asset import LOGIN_AGE_RATING, LOGIN_START, LOGIN_UPDATE_CHECK, LOGIN_UPDATE_CONFIRM
from module.exception import GameNotRunningError
from module.ocr.ocr import Ocr
from tasks.base.ui import UI

# Progress of a resource update at the bottom of the title artwork:
# "(91.66%)", "12.88M/s(412.12M/454.82M)", "更新中", then "资源合并中"
OCR_UPDATE_PROGRESS = Ocr((0, 560, 1280, 720), name='OCR_UPDATE_PROGRESS')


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

    def update_progress(self):
        """
        Returns:
            str: Text of the resource update progress, '' if no update is going on
        """
        texts = [r.ocr_text for r in OCR_UPDATE_PROGRESS.detect_and_ocr(self.device.image)]
        text = ' '.join(texts)
        if '更新中' in text or '资源合并' in text or 'M/s' in text:
            return text
        return ''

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
        # A big resource update takes longer than the stuck timer, its progress keeps the login alive
        update_timer = Timer(20).start()
        update_progress = ''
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

            # A resource update before login: 需要更新…的游戏资源 with 退出 / 确定. The download and the
            # merge of the resources follow on the title artwork, then the login goes on as usual
            if self.appear(LOGIN_UPDATE_CHECK) and self.appear_then_click(LOGIN_UPDATE_CONFIRM, interval=5):
                logger.info('Game resource update, download it')
                continue
            if update_timer.reached():
                update_timer.reset()
                progress = self.update_progress()
                if progress and progress != update_progress:
                    logger.info(f'Resource update: {progress}')
                    self.device.stuck_record_clear()
                update_progress = progress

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
        if hasattr(self.device, 'reconnect'):
            self.device.reconnect()
        else:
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
