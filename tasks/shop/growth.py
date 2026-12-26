"""
What the growth plans are short of, for the shops that buy it before anything else: the 灵粹 and gear materials of the
characters (Planner) and the 回响 of the kibo that are raised (KiboPlanner).
"""
from alasio.logger import logger

from tasks.grow.feed import grow_wanted, item_kinds
from tasks.kibo_planner.model import kibo_plan_load
from tasks.planner.model import item_text, plan_load, plan_save
from tasks.shop.planner import goods_class


class GrowthShop:
    def growth_needs(self, goods):
        """
        Args:
            goods (list[ShopGoods]): Of the shop

        Returns:
            list[tuple[tuple, int]] | None: What the growth plan is short of and this shop sells, in the order of the
                plan, for plan_purchase(). Items only: 尤尼 and experience come in all day and have classes of their
                own. None if it is not known: no plan yet, or a bag that was not read to its end
        """
        plan = plan_load(self.config)
        if plan is None or not plan.stock_full:
            return None
        sold = {tuple(g.item[:2]) for g in goods if g.item[0] == 'common_item'}
        needs = [(need.item, need.short) for need in plan.needs if need.short > 0 and need.item in sold]
        logger.attr('ShopGrowth', ', '.join(f'{item_text(item)} {short}' for item, short in needs) or 'nothing')
        return needs

    def growth_fed(self, bought, needs):
        """
        Count what was bought for the growth plan into it, so that Dungeon does not farm it today, and call Grow if it
        waits for this. After each purchase: a run that is cut off is repeated, and would buy for the same needs again.

        Args:
            bought (list[tuple[ShopGoods, int]]):
            needs (list[tuple[tuple, int]]): growth_needs()
        """
        short = {item for item, _ in needs}
        fed = [(tuple(g.item[:2]), n * g.item[2]) for g, n in bought if tuple(g.item[:2]) in short]
        if not fed:
            return
        plan = plan_load(self.config)
        for item, amount in fed:
            plan.take(item, amount)
        plan_save(self.config, plan)
        logger.attr('ShopGrowthBought', ', '.join(f'{item_text(item)} {amount}' for item, amount in fed))
        if grow_wanted(self.config, item_kinds(item for item, _ in fed)):
            self.config.task_call('Grow', force_call=False)

    def kibo_needs(self, goods):
        """
        Args:
            goods (list[ShopGoods]): Of the shop

        Returns:
            dict[tuple, int] | None: Its goods for kibo -> how many the kibo plan is short of, 0 for those of a kibo it
                does not raise, for `enough` of plan_purchase(). It raises the kibo its characters carry and those
                TeamSet levels to take their place, or the player's own combat goals (KiboPlanner). None if that is not
                known: no plan that raises one, or the species of a carried kibo not read
        """
        plan = kibo_plan_load(self.config)
        raised = [goal.species_id for goal in plan.goals if goal.kind == 'combat_build']
        if not all(raised) or not raised:
            return None
        short = {row.item: row.short for row in plan.rows}
        return {item: short.get(item, 0) for item in (tuple(g.item[:2]) for g in goods if goods_class(g) == 'kibo')}
