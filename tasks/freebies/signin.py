from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import EVENT_CHECK, EVENT_GOTO_SIGNIN, SIGNIN_CHECK
from tasks.base.page import page_event
from tasks.base.ui import UI


class SignIn(UI):
    def signin_claim(self):
        """
        Claim today's tile of the sign-in page 来自星海的礼赠, then close it.

        Returns:
            bool: If entered the sign-in page

        Pages:
            in: Any
            out: page_event
        """
        logger.hr('Sign-in', level=2)
        self.ui_ensure(page_event)
        # A click right after the events page opens is ignored while the page animates in
        settle = Timer(1.5, count=3).start()
        # The entry leaves the page once every tile is claimed
        missing = Timer(3, count=6)
        for _ in self.loop(timeout=12):
            if self.appear(SIGNIN_CHECK):
                break
            if not settle.reached():
                continue
            if self.appear_then_click(EVENT_GOTO_SIGNIN, interval=5):
                missing.clear()
                continue
            if self.appear(EVENT_CHECK) and not self.appear(EVENT_GOTO_SIGNIN):
                missing.start()
                if missing.reached():
                    logger.info('No sign-in on the events page, every day of it is claimed')
                    return False
                continue
            missing.clear()
        else:
            logger.warning('Sign-in page not found on the events page')
            return False

        # handle_signin() claims and closes, it is also the popup handler of the login
        for _ in self.loop():
            if self.handle_reward():
                continue
            if self.handle_signin():
                continue
            if self.appear(EVENT_CHECK):
                break
        return True
