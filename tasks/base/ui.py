from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MAIN_GOTO_MENU, MENU_BACK, MENU_CLOSE
from module.exception import GameNotRunningError, GameStuckError
from tasks.base.page import Page, page_main
from tasks.base.popup import PopupHandler


class UI(PopupHandler):
    ui_current: Page

    def ui_page_appear(self, page, interval=0):
        """
        Args:
            page (Page):
            interval:
        """
        if page == page_main:
            return self.is_in_main(interval=interval)
        return self.appear(page.check_button, interval=interval)

    def is_in_main(self, interval=0):
        """
        Returns:
            bool: If on the world HUD, where the character can move
        """
        if not self.appear(MAIN_GOTO_MENU, interval=interval):
            return False
        # A template matches whatever the brightness is, the HUD dimmed under a
        # popup is not the main page: the glyph has to be bright
        if not self.image_color_count(MAIN_GOTO_MENU, color=(255, 255, 255), threshold=180, count=150):
            return False
        return True

    def ui_get_current_page(self, skip_first_screenshot=True):
        """
        Args:
            skip_first_screenshot:

        Returns:
            Page:

        Raises:
            GameNotRunningError:
            GameStuckError: If the page stays unknown
        """
        logger.info('UI get current page')
        app_checked = False
        timeout = Timer(15, count=30).start()
        for _ in self.loop(skip_first=skip_first_screenshot and self.device.has_cached_screenshot()):
            # End
            if timeout.reached():
                break

            # Known pages
            for page in Page.iter_pages():
                if page.check_button is None:
                    continue
                if self.ui_page_appear(page=page):
                    logger.attr('UI', page.name)
                    self.ui_current = page
                    return page

            # Unknown page but able to handle
            logger.info('Unknown ui page')
            if self.ui_additional():
                timeout.reset()
                continue
            # A confirm dialog nobody asked for, e.g. 是否要进入家园 after a misclick
            if self.handle_popup_cancel():
                timeout.reset()
                continue
            # Most full screen pages have the same X at the top right, sub pages have a return arrow there,
            # closing them one by one ends on a known page
            if self.appear_then_click(MENU_CLOSE, interval=2):
                timeout.reset()
                continue
            if self.handle_ui_back():
                timeout.reset()
                continue

            if not app_checked:
                app_checked = True
                if not self.device.app_is_running():
                    raise GameNotRunningError('Game not running')

        # Unknown page. The scheduler restarts the game and reruns the task,
        # a page that survives restarts ends in a request for human takeover.
        logger.warning('Unknown ui page')
        logger.attr('EMULATOR__SCREENSHOT_METHOD', self.config.Emulator.ScreenshotMethod)
        logger.attr('EMULATOR__CONTROL_METHOD', self.config.Emulator.ControlMethod)
        logger.warning(f'Supported page: {[str(page) for page in Page.iter_pages()]}')
        logger.warning('Supported page: Any page with an X or a return arrow at the upper-right')
        raise GameStuckError('Unknown ui page')

    def ui_goto(self, destination, skip_first_screenshot=True):
        """
        Args:
            destination (Page):
            skip_first_screenshot:
        """
        # Create connection
        Page.init_connection(destination)
        self.interval_clear(list(Page.iter_check_buttons()))

        logger.hr(f'UI goto {destination}')
        for _ in self.loop(skip_first=skip_first_screenshot):
            # Destination page
            if self.ui_page_appear(destination):
                logger.info(f'Page arrive: {destination}')
                break

            # Other pages
            clicked = False
            for page in Page.iter_pages():
                if page.parent is None or page.check_button is None:
                    continue
                if self.ui_page_appear(page, interval=4):
                    logger.info(f'Page switch: {page} -> {page.parent}')
                    button = page.links[page.parent]
                    self.device.click(button)
                    self.interval_reset(button)
                    # A screen can be two pages, e.g. the cooking pot is a production panel too. The other
                    # one would be closed again while the panel fades out, closing what is under it.
                    self.interval_reset([p.check_button for p in Page.iter_pages()
                                         if p.check_button is not None and self.appear(p.check_button)], interval=4)
                    clicked = True
                    break
            if clicked:
                continue

            # Additional
            if self.ui_additional():
                continue

        # Reset connection
        Page.clear_connection()

    def ui_ensure(self, destination, skip_first_screenshot=True):
        """
        Args:
            destination (Page):
            skip_first_screenshot:

        Returns:
            bool: If UI switched.
        """
        logger.hr('UI ensure')
        self.ui_get_current_page(skip_first_screenshot=skip_first_screenshot)
        if self.ui_current == destination:
            logger.info('Already at %s' % destination)
            return False
        else:
            logger.info('Goto %s' % destination)
            self.ui_goto(destination, skip_first_screenshot=True)
            return True

    def ui_goto_main(self):
        return self.ui_ensure(destination=page_main)

    def ui_click(self, click_button, check_button, appear_button=None, additional=None,
                 retry_wait=4, skip_first_screenshot=True):
        """
        Click `click_button` until `check_button` appears

        Args:
            click_button (Asset):
            check_button (Asset | callable | list[Asset]):
            appear_button (Asset | callable | list[Asset]): Click only when it appears, default to click_button
            additional (callable): Extra handler called on every screenshot, returns True if it did something
            retry_wait (int, float):
            skip_first_screenshot (bool):
        """
        if appear_button is None:
            appear_button = click_button
        logger.info(f'UI click: {appear_button} -> {check_button}')

        def process_appear(button):
            if callable(button) and not hasattr(button, 'name'):
                return button()
            if isinstance(button, (list, tuple)):
                return any(self.appear(b) for b in button)
            return self.appear(button)

        click_timer = Timer(retry_wait, count=int(retry_wait // 0.5))
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if process_appear(check_button):
                break

            # Click
            if click_timer.reached():
                if process_appear(appear_button):
                    self.device.click(click_button)
                    click_timer.reset()
                    continue
            if additional is not None:
                if additional():
                    continue

    def handle_ui_back(self, interval=2):
        """
        The return arrow at the top right of a sub page

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(MENU_BACK, interval=interval):
            return True
        # Over the 3D scene the background behind the arrow changes with the place and the time of day
        if self.match_white(MENU_BACK, interval=interval):
            self.device.click(MENU_BACK)
            return True
        return False

    def ui_additional(self):
        """
        Handle the popups that may show up on any page.

        Returns:
            bool: If handled any popup.
        """
        # never stay on a page that sells for premium currency
        if self.handle_premium_shop():
            return True
        if self.handle_reward():
            return True
        # Opens by itself on the first login after the daily reset
        if self.handle_signin():
            return True
        if self.handle_story_skip():
            return True
        if self.handle_duel_leftover():
            return True

        return False
