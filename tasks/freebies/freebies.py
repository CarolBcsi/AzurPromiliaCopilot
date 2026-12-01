from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import EVENT_CHECK, EVENT_GOTO_SIGNIN, MAIL_CHECK, MAIL_CLAIM_ALL, SIGNIN_CHECK
from tasks.base.page import page_event, page_mail
from tasks.base.ui import UI


class Freebies(UI):
    def mail_claim_all(self):
        """
        Claim the attachments of every mail. Mails are never deleted.
        全部领取 looks the same whether something is left or not,
        so click it once and wait for the reward popup that follows a claim.

        Returns:
            bool: If claimed anything

        Pages:
            in: Any
            out: page_mail
        """
        logger.hr('Mail', level=2)
        self.ui_ensure(page_mail)
        claimed = False
        clicked = False
        wait = Timer(3, count=6)
        for _ in self.loop():
            if self.handle_reward():
                claimed = True
                wait.reset()
                continue
            if not self.appear(MAIL_CHECK):
                continue
            if not clicked:
                if self.appear_then_click(MAIL_CLAIM_ALL, interval=3):
                    clicked = True
                    wait.reset()
                continue
            if wait.reached():
                break
        logger.attr('MailClaimed', claimed)
        return claimed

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
        for _ in self.loop(timeout=12):
            if self.appear(SIGNIN_CHECK):
                break
            if not settle.reached():
                continue
            if self.appear_then_click(EVENT_GOTO_SIGNIN, interval=5):
                continue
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

    @alasio_task('Freebies')
    def run(self):
        if self.config.Freebies.Mail:
            self.mail_claim_all()
        if self.config.Freebies.SignIn:
            self.signin_claim()
        self.config.task_delay(server_update=True)
