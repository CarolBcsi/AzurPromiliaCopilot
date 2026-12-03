from collections import Counter

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import getnow
from alasio.logger import logger

from tasks.base.page import page_home
from tasks.home.collect import HomeCollect
from tasks.home.construct import HomeConstruct
from tasks.home.cook import HomeCook
from tasks.home.farm import HomeFarm
from tasks.home.feed import HomeFeed
from tasks.home.forge import HomeForge
from tasks.home.hatch import HomeHatch
from tasks.home.labour import HomeLabour
from tasks.home.scene import HomeExpand
from tasks.home.order import HomeOrder
from tasks.home.produce import HomeProduce


class Home(HomeCollect, HomeExpand, HomeFarm, HomeCook, HomeFeed, HomeHatch, HomeLabour, HomeForge, HomeConstruct,
           HomeProduce, HomeOrder):
    @alasio_task('Home')
    def run(self):
        """
        One trip to the homestead hub: collect, labour, fields, farm, cook, feed, hatch, orders, production.
        Cooking comes before feeding so the food cooked from fresh wheat is fed in the same run.
        Goods made for the orders are taken by the collect of the next run, which then submits them.
        """
        # cooking, feeding and orders count for daily / weekly quests
        quest = False
        self.home_needs = Counter()
        if self.config.HomeCollect.Enable:
            self.collect_all()
        self.ui_ensure(page_home)
        self.home_state()
        # free places at once, a full pool once a day for better kibo
        if self.config.HomeLabour.Enable and (self.hub_chips.get('workers', 0) > 0 or self.labour_upgrade_due()):
            self.labour()
        if self.config.HomeBuild.Enable:
            # 家园扩建 opens new ground, then the buildings and the fields go on it
            self.expand()
            self.build_fields()
            self.construct()
        if self.config.HomeFarm.Enable:
            self.farm()
        if self.config.HomeCook.Enable:
            quest |= self.cook() > 0
        if self.config.HomeFeed.Enable:
            quest |= self.feed() > 0
        if self.config.HomeHatch.Enable:
            self.hatch()
        if self.config.HomeForge.Enable:
            # before production: what the forge lacks is made with the order goods
            quest |= self.forge() > 0
        if self.config.HomeOrder.Enable and self.config.HomeOrder.MaxSubmit > 0:
            quest |= self.order_submit_all() > 0
        produce = 0
        if self.config.HomeProduce.Enable:
            produce = self.produce()

        if self.config.HomeProduce.Enable:
            self.home_needs_save()
        if quest:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)

        minutes = self.config.Home.RunInterval * 60
        if produce:
            # back when the goods are done, the buildings work faster than the base time of the recipes
            minutes = min(minutes, max(5, produce // 60 + 2))
        target = None
        if self.config.HomeProduce.Enable:
            # A run before the goods of an earlier one are done (server update, started by hand) finds the
            # buildings busy, their names under bubbles; the time the earlier run set stays if it is sooner.
            previous = self.config.Scheduler.NextRun
            if previous is not None and previous > getnow():
                target = previous
        logger.info(f'Home done, next run in {minutes} min or after the server update'
                    + (f' or at {target.astimezone()}' if target else ''))
        self.config.task_delay(minute=minutes, server_update=True, target=target)
