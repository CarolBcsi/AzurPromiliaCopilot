from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.home.collect import HomeCollect
from tasks.home.cook import HomeCook
from tasks.home.farm import HomeFarm
from tasks.home.feed import HomeFeed
from tasks.home.hatch import HomeHatch
from tasks.home.order import HomeOrder


class Home(HomeCollect, HomeFarm, HomeCook, HomeFeed, HomeHatch, HomeOrder):
    @alasio_task('Home')
    def run(self):
        """
        One trip to the homestead hub: collect, farm, cook, feed, hatch, orders.
        Cooking comes before feeding so the food cooked from fresh wheat is fed in the same run.
        """
        # cooking, feeding and orders count for daily / weekly quests
        quest = False
        if self.config.HomeCollect.Enable:
            self.collect_all()
        if self.config.HomeFarm.Enable:
            self.farm()
        if self.config.HomeCook.Enable:
            quest |= self.cook() > 0
        if self.config.HomeFeed.Enable:
            quest |= self.feed() > 0
        if self.config.HomeHatch.Enable:
            self.hatch()
        if self.config.HomeOrder.Enable and self.config.HomeOrder.MaxSubmit > 0:
            quest |= self.order_submit_all() > 0

        if quest:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)

        hours = self.config.Home.RunInterval
        logger.info(f'Home done, next run in {hours}h or after the server update')
        self.config.task_delay(minute=hours * 60, server_update=True)
