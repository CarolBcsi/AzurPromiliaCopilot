from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.event.delivery import EventDeliver, delivery_needs_clear
from tasks.freebies.achievement import AchievementReward
from tasks.freebies.codex import CodexReward
from tasks.freebies.event import EventReward
from tasks.freebies.journey import JourneyReward
from tasks.freebies.mail import Mail
from tasks.freebies.pami import PamiLetterReward
from tasks.freebies.shop import ShopReward
from tasks.freebies.signin import SignIn


class Freebies(Mail, SignIn, JourneyReward, EventReward, CodexReward, AchievementReward, ShopReward, PamiLetterReward):
    @alasio_task('Freebies')
    def run(self):
        if self.config.Freebies.Mail:
            self.mail_claim_all()
        if getattr(self.config.Freebies, 'Pami', True):
            self.pami_check_shiny_sightings()
        if self.config.Freebies.SignIn:
            self.signin_claim()
        # Before the events, some event tasks count the points of the journey record
        if self.config.Freebies.Journey:
            self.journey_claim_all()
        if self.config.Freebies.Event:
            self.event_claim_all()
        if self.config.Freebies.Codex:
            self.codex_claim()
        if self.config.Freebies.Achievement:
            self.achievement_claim()
        if self.config.Freebies.Shop:
            if getattr(self.device, 'shop_ready', True):
                self.shop_claim_all()
            else:
                logger.warning('The shop of this server is not supported yet: its free packs are not claimed')
        # Last: it is the only step that may walk in the homestead, the free rewards do not wait for it
        if self.config.Freebies.EventDelivery:
            EventDeliver(self.config, self.device).event_deliver_all(self.event_dotted)
        else:
            delivery_needs_clear(self.config)
        self.config.task_delay(server_update=True)
