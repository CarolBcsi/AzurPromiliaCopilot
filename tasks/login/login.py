from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.login.asset import LOGIN_AGE_RATING, LOGIN_START, LOGIN_UPDATE_CHECK, LOGIN_UPDATE_CONFIRM
from module.base.button import ClickButton
from module.exception import GameNotRunningError, RequestHumanTakeover
from module.ocr.ocr import Ocr
from tasks.base.ui import UI

# Progress of a resource update at the bottom of the title artwork:
# "(91.66%)", "12.88M/s(412.12M/454.82M)", "更新中", then "资源合并中"
OCR_UPDATE_PROGRESS = Ocr((0, 560, 1280, 720), name='OCR_UPDATE_PROGRESS')
# Centered modal region used by Bilibili Game SDK (B服) and CN channel SDK user-agreement / one-click login cards
OCR_CHANNEL_SDK = Ocr((180, 70, 1100, 660), name='OCR_CHANNEL_SDK')
SDK_AGREEMENT_SCROLL_START = (640, 390)
SDK_AGREEMENT_SCROLL_END = (640, 220)

SDK_FORBIDDEN_WORDS = ('秘虹晶', '购买', '支付', '充值', '金额', '抽取', '放生', '解散', '注销')
SDK_REALNAME_WORDS = ('实名认证', '身份证号', '真实姓名')
SDK_MANUAL_INPUT_WORDS = ('请输入手机号', '请输入密码', '请输入账号', '获取验证码', '扫码登录')
SDK_SAVED_ACCOUNT_MARKERS = (
    '欢迎回来', '切换账号', '其他账号', '其他方式', '上次登录', '已登录', '授权登录', '一键登录', '快速游戏',
    '哔哩哔哩', 'bilibili',
)
SDK_LOGIN_BTN_TEXTS = ('登录', '进入游戏', '确认登录', '授权登录', '立即登录', '一键登录')
SDK_AGREE_BTN_TEXTS = ('同意', '同意并继续', '同意并进入')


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

    def handle_channel_sdk_login(self, rows=None) -> bool:
        """
        Handle pre-title Bilibili Game SDK (B服) and CN channel SDK dialogs safely:
        1. Authorized game / channel SDK User Agreement & Privacy Policy (`用户协议` + `隐私政策` -> `同意`).
        2. Saved-account one-click SDK login confirm (`登录` / `进入游戏` / `授权登录`, never `切换账号`).
        3. Pre-login `适龄提示` / `健康游戏忠告` notice dismissal (`知道了` / `确定`).
        4. Clean `RequestHumanTakeover` when initial manual sign-in or real-name verification is required.
        """
        if rows is None:
            rows = OCR_CHANNEL_SDK.detect_and_ocr(self.device.image)
        if not rows:
            return False

        texts = [str(r.ocr_text or '').replace(' ', '').strip() for r in rows]
        joined = ' '.join(t for t in texts if t)
        if not joined:
            return False
        if any(bad in joined for bad in SDK_FORBIDDEN_WORDS):
            return False
        if any(rn in joined for rn in SDK_REALNAME_WORDS):
            logger.critical('Channel SDK requested real-name verification; waiting for user manual completion')
            raise RequestHumanTakeover

        # 1. User Agreement & Privacy Policy modal (authorized by project rules)
        if '协议' in joined and '隐私' in joined:
            agree_btn = None
            read_row = None
            for r, txt in zip(rows, texts):
                if txt in SDK_AGREE_BTN_TEXTS or (txt.startswith('同意') and '不同意' not in txt and len(txt) <= 6):
                    agree_btn = r.button
                if ('已阅读' in txt or '阅读并同意' in txt) and read_row is None:
                    read_row = r.button
            if agree_btn is not None:
                attempts = getattr(self, '_sdk_agree_attempts', 0)
                if attempts >= 1:
                    if read_row is not None:
                        x1, y1, _x2, y2 = read_row.area
                        cy = (y1 + y2) // 2
                        cx = max(185, x1 - 18)
                        self.device.click(ClickButton((cx - 10, cy - 10, cx + 10, cy + 10), name='SDK_AGREE_CHECKBOX'))
                    if hasattr(self.device, 'swipe'):
                        self.device.swipe(SDK_AGREEMENT_SCROLL_START, SDK_AGREEMENT_SCROLL_END)
                self._sdk_agree_attempts = attempts + 1
                logger.info('Accepting game / channel SDK User Agreement & Privacy Policy')
                self.device.click(agree_btn)
                return True

        # 2. Saved-account Bilibili (B服) & channel SDK login card
        joined_lower = joined.lower()
        needs_manual = any(w in joined for w in SDK_MANUAL_INPUT_WORDS)
        has_saved_context = any(m in joined or m in joined_lower for m in SDK_SAVED_ACCOUNT_MARKERS)

        login_btn = None
        for r, txt in zip(rows, texts):
            if any(skip in txt for skip in ('切换', '其他', '注册', '找回', '退出', '不同意', '拒绝')):
                continue
            if txt in SDK_LOGIN_BTN_TEXTS:
                login_btn = r.button
                break

        if needs_manual and not ('快速游戏' in joined or ('进入游戏' in joined and has_saved_context)):
            misses = getattr(self, '_sdk_unauth_frames', 0) + 1
            self._sdk_unauth_frames = misses
            if misses >= 4:
                logger.critical(
                    'Channel SDK requires initial account sign-in; please sign into your Bilibili/channel account once'
                )
                raise RequestHumanTakeover
            return False

        self._sdk_unauth_frames = 0
        if has_saved_context and login_btn is not None:
            logger.info('Confirming saved Bilibili / channel SDK account login')
            self.device.click(login_btn)
            return True

        # 3. Pre-login age-rating / health notice dialog (`适龄提示` / `健康游戏忠告`)
        if '适龄提示' in joined or '健康游戏忠告' in joined:
            for r, txt in zip(rows, texts):
                if txt in ('知道了', '确定', '确认'):
                    logger.info('Dismissing pre-login age/health notice')
                    self.device.click(r.button)
                    return True

        # 4. Title-screen `开始旅程` text fallback (when fade animation or CloudWeb stream compression
        # causes `LOGIN_START` template matching to miss on the first frame)
        for _r, txt in zip(rows, texts):
            if txt == '开始旅程' or ('开始旅程' in txt and len(txt) <= 8):
                logger.info('Clicking title-screen 开始旅程 via OCR')
                self.device.click(LOGIN_START)
                self._login_start_clicked = True
                return True

        return False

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
        start_timeout = Timer(25).start()
        start_seen = False
        sdk_timer = Timer(2.5).start()
        self._sdk_agree_attempts = 0
        self._sdk_unauth_frames = 0
        self._login_start_clicked = False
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

            # Watch if game alive (tolerating transient channel SSO SDK overlay windows on B服 / 渠道服)
            if app_timer.reached():
                if self.device.app_is_running():
                    start_seen = True
                elif (
                    hasattr(self.device, 'is_channel_sdk_focused')
                    and self.device.is_channel_sdk_focused()
                    and hasattr(self.device, 'app_process_alive')
                    and self.device.app_process_alive()
                ):
                    logger.info(f'Channel SDK overlay active ({self.device.app_current()}), waiting for SDK login')
                elif (
                    not start_seen
                    and not start_timeout.reached()
                    and hasattr(self.device, 'app_process_alive')
                    and self.device.app_process_alive()
                ):
                    logger.info('Game process alive, waiting for foreground window')
                else:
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
                self._login_start_clicked = True
                title_timer.clear()
                continue
            # B服 (Bilibili SDK) & multi-channel SDK User Agreement / one-click saved-account login modal
            # (skip heavy full-screen OCR once 开始旅程 was clicked and the title screen gave way to loading)
            on_title = self.appear(LOGIN_AGE_RATING)
            if sdk_timer.reached() and (not self._login_start_clicked or on_title):
                sdk_timer.reset()
                if self.handle_channel_sdk_login():
                    title_timer.clear()
                    continue
            if on_title:
                if not title_timer.started():
                    title_timer.start()
                if title_timer.reached():
                    logger.info('Title page without start label, click start anyway')
                    self.device.click(LOGIN_START)
                    self._login_start_clicked = True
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
