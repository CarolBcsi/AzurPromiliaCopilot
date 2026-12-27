"""
Eggs that can hatch one of the last species never star-linked, for 危机讨伐 (ShopCrisis.MissingEggs, off by default).
These species are hard to meet in the wild, and an egg of that shop has one with up to a third. The eggs are dear (80
钥晶片, the 潜能训练补给 of a week are 92), so only when few species are missing, one egg a day, and none while such an
egg waits in the bag or in a hatchery: it may bring the species already.
"""
from alasio.logger import logger

from tasks.codex.plan import egg_gains
from tasks.home.hatch_rows import HatchRows
from tasks.kibo.collector import EGG_CHANCE, open_gains
from tasks.kibo.keywords import KiboSpecies

# With more species missing the wild and the eggs of the bag bring them for nothing
MISSING_MOST = 5


class MissingEggShop:
    def missing_eggs(self, goods):
        """
        Args:
            goods (list[ShopGoods]): Of the shop

        Returns:
            list[ShopGoods]: Its eggs that hatch a missing species with EGG_CHANCE or more, the best chance for the
                price first, for plan_purchase(). Empty if none is to be bought today
        """
        if not (self.config.is_task_enabled('HomeHatch')
                and self.config.cross_get('HomeHatch', 'HomeHatch', 'Incubate', default=True)):
            logger.info('没开自动孵化，不为没星结过的奇波买蛋 / '
                        'HomeHatch starts no eggs, none is bought for a missing species')
            return []
        missing = sorted(open_gains(self.config))
        names = '、'.join(KiboSpecies.instances[s].cn for s in missing[:MISSING_MOST])
        if not missing or len(missing) > MISSING_MOST:
            logger.info(f'还有 {len(missing)} 种奇波没星结过，{MISSING_MOST} 种以内才为它们买蛋 / '
                        f'{len(missing)} species were never star-linked, eggs are bought for the last {MISSING_MOST}')
            return []
        chances = {egg: chance for egg, chance in egg_gains(dict.fromkeys(missing, 1.)).items() if chance >= EGG_CHANCE}
        eggs = [g for g in goods if g.item[0] == 'pet_egg' and g.item[1] in chances]
        if not eggs:
            logger.info(f'这里的蛋孵不出 {names} / No egg here hatches one of them')
            return []
        if HatchRows.for_config(self.config).waiting(chances):
            logger.info(f'今天已经买过，或者还有能孵出 {names} 的蛋没孵完，先不买 / '
                        f'One was bought today, or one is still in the bag or in a hatchery')
            return []
        eggs.sort(key=lambda g: (-chances[g.item[1]] / g.price, g.id))
        logger.attr('ShopMissingEggs', ', '.join(f'{g.cn} {chances[g.item[1]]:.0%}' for g in eggs) + f' ({names})')
        return eggs

    def missing_egg_bought(self, goods):
        """
        Args:
            goods (ShopGoods): What was bought, noted if it is an egg
        """
        if goods.item[0] == 'pet_egg':
            HatchRows.for_config(self.config).bought(goods.item[1])
