from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import MAIL_CHECK, MAIL_CLAIM_ALL
from tasks.base.page import page_mail
from tasks.base.ui import UI


class Mail(UI):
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
        # The button fades in with the page
        missing = Timer(6, count=12)
        for _ in self.loop():
            if self.handle_reward():
                claimed = True
                wait.reset()
                continue
            if not self.appear(MAIL_CHECK):
                missing.clear()
                continue
            if not clicked:
                if self.appear_then_click(MAIL_CLAIM_ALL, interval=3):
                    clicked = True
                    wait.reset()
                elif missing.start().reached():
                    logger.warning('No button 全部领取 on the mail page, no mail claimed')
                    break
                continue
            if wait.reached():
                break
        logger.attr('MailClaimed', claimed)
        return claimed
