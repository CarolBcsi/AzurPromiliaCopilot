from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.home.keywords import HomeSeed
from tasks.item.icon import SCALE_BAG, SCALE_HOME_STRIP, ItemIcon, item_find
from tasks.item.keywords import Item

BAG_GRID = (100, 130, 900, 680)
SEED_STRIP = (60, 550, 1160, 680)
# 原初水滴 and the expiring 凝萃原初水滴
POTION = ItemIcon(Item.find(100000))
POTION_EXPIRING = ItemIcon(Item.find(100010))


def seed_icons():
    """One icon per kind of seed, the qualities of a seed share its picture"""
    icons = {}
    for seed in HomeSeed.all():
        item = Item.find_or_none(seed.seed_item)
        if item is not None and item.icon_file:
            icons.setdefault(item.icon, ItemIcon(item))
    return list(icons.values())


class TestItemIcon:
    @image('item/bag.webp')
    def test_potions_in_bag(self, main: UI):
        found = item_find(main.device.image, [POTION, POTION_EXPIRING], BAG_GRID, SCALE_BAG)
        # third and fourth cell of the first row
        x1, y1, x2, y2 = found[POTION].area
        assert 305 <= x1 and x2 <= 403 and 138 <= y1 and y2 <= 225
        x1, y1, x2, y2 = found[POTION_EXPIRING].area
        assert 405 <= x1 and x2 <= 503 and 138 <= y1 and y2 <= 225

    @image('item/seed_warehouse.webp')
    def test_no_potion_among_seeds(self, main: UI):
        assert not item_find(main.device.image, [POTION, POTION_EXPIRING], SEED_STRIP, SCALE_HOME_STRIP)

    @image('item/seed_warehouse.webp')
    def test_seeds(self, main: UI):
        found = item_find(main.device.image, seed_icons(), SEED_STRIP, SCALE_HOME_STRIP)
        # from left to right: 金麦, 丰盈玉米, 新月薯, 狼椒
        names = [icon.item.cn for icon, _ in sorted(found.items(), key=lambda kv: kv[1].area[0])]
        assert names[:4] == ['普通金麦种子', '普通丰盈玉米种子', '普通新月薯种子', '普通狼椒种子']
        wheat = ItemIcon(Item.find(310001)).find(main.device.image, SEED_STRIP, SCALE_HOME_STRIP)
        assert 72 <= wheat.area[0] and wheat.area[2] <= 176
