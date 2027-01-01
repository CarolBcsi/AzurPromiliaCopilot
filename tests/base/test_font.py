"""
The Japanese client draws its serif titles in a round gothic font on some phones (01-01, a player's log: the tab of
漫遊記 0.649, the receipt of the homestead 0.761). These signs carry no text: they hold with the words painted over,
in both languages.
"""
import pytest
from alasio.base.image.imfile import image_load

from assets.base.page.asset import MENU_CHECK
from assets.battle_pass.asset import SOUL_GET, TAB_REWARD_ON, TAB_TASK_ON
from assets.codex.shop.asset import SHOP_CHECK
from assets.home.farm.asset import SEED_CHECK
from assets.home.hub.asset import HARVEST_CHECK, HOME_GOTO_SALE, UPGRADE_CHECK
from assets.home.ranch.asset import RANCH_CARD
from assets.home.sale.asset import SALE_CHECK, SALE_TITLE
from assets.home.scene.asset import SEED_SHOP_CHECK
from assets.home.tech.asset import TECH_CHECK, TECH_GOTO_TREE_1, TECH_GOTO_TREE_2, TECH_GOTO_TREE_3
from assets.kiboduel.asset import DUEL_GOTO_MAP
from assets.map.bigmap.asset import BIGMAP_MARK_CHECK
from assets.shop.world.asset import WORLD_SHOP_CHECK
from assets.trial.asset import LEVEL_PAGE_1, LEVEL_PAGE_2, LEVEL_PAGE_3, MAP_LEVEL_1, MAP_LEVEL_2, MAP_LEVEL_3
from module.base.button import get_button
from module.base.lang import set_game_lang

# The asset, a frame of it and where the words are
SIGNS = [
    (TAB_REWARD_ON, 'battle_pass/reward', (494, 676, 543, 708)),
    (TAB_TASK_ON, 'battle_pass/task_daily', (752, 678, 833, 705)),
    (TAB_TASK_ON, 'battle_pass/jp_page', (752, 678, 833, 705)),
    (HARVEST_CHECK, 'home/harvest', (568, 189, 731, 217)),
    (UPGRADE_CHECK, 'home/upgrade', (552, 252, 730, 278)),
    (UPGRADE_CHECK, 'home/jp_upgrade', (552, 252, 730, 278)),
    (MENU_CHECK, 'base/menu', (1060, 522, 1120, 550)),
    (SOUL_GET, 'battle_pass/soul_get', (1163, 633, 1228, 654)),
    (SOUL_GET, 'event/sim/jp_sim_soul', (1163, 633, 1228, 654)),
    (SHOP_CHECK, 'codex/shop_top', (235, 100, 356, 140)),
    (SEED_CHECK, 'home/seed_empty', (588, 95, 696, 131)),
    (SEED_CHECK, 'home/jp_seed_card', (588, 95, 696, 131)),
    (HOME_GOTO_SALE, 'home/hub', (216, 509, 320, 538)),
    (HOME_GOTO_SALE, 'home/jp_hub', (216, 509, 320, 538)),
    (RANCH_CARD, 'home/ranch_card', (550, 195, 662, 214)),
    (RANCH_CARD, 'home/jp_ranch_card', (550, 195, 662, 214)),
    (SALE_CHECK, 'home/sale_empty', (438, 127, 548, 155)),
    (SALE_CHECK, 'home/jp_sale_empty', (438, 127, 548, 155)),
    (SALE_TITLE, 'home/sale_empty', (934, 110, 1046, 138)),
    (SALE_TITLE, 'home/jp_sale_cart', (934, 110, 1046, 138)),
    (SEED_SHOP_CHECK, 'home/seed_shop', (200, 104, 392, 138)),
    (SEED_SHOP_CHECK, 'home/jp_seed_pack', (200, 104, 392, 138)),
    (TECH_CHECK, 'home/tech_page_flowers', (838, 326, 872, 348)),
    (TECH_CHECK, 'home/jp_tech_landing', (838, 326, 872, 348)),
    (TECH_GOTO_TREE_1, 'home/jp_tech_landing', (838, 326, 872, 348)),
    (TECH_GOTO_TREE_2, 'home/jp_tech_landing', (1132, 296, 1168, 319)),
    (TECH_GOTO_TREE_3, 'home/jp_tech_landing', (1039, 600, 1078, 622)),
    (DUEL_GOTO_MAP, 'kiboduel/center', (1071, 562, 1189, 588)),
    (DUEL_GOTO_MAP, 'kiboduel/jp_duel_center', (1071, 562, 1189, 588)),
    (BIGMAP_MARK_CHECK, 'map/bigmap/mark', (902, 40, 1002, 70)),
    (BIGMAP_MARK_CHECK, 'map/jp_marker_tracked', (902, 40, 1002, 70)),
    (WORLD_SHOP_CHECK, 'shop/world_fruit', (214, 104, 368, 137)),
    (WORLD_SHOP_CHECK, 'shop/world_books', (214, 104, 368, 137)),
    (WORLD_SHOP_CHECK, 'shop/jp_world_town_shop', (214, 104, 368, 137)),
    (WORLD_SHOP_CHECK, 'shop/jp_world_traveller_panel', (214, 84, 368, 114)),
]
# Two signs of one page
PAGES = ({SALE_CHECK, SALE_TITLE}, {TECH_CHECK, TECH_GOTO_TREE_1, TECH_GOTO_TREE_2, TECH_GOTO_TREE_3})


@pytest.mark.parametrize('lang', ['cn', 'jp'])
@pytest.mark.parametrize('asset, frame, words', SIGNS, ids=lambda v: getattr(v, 'name', None))
def test_sign_without_words(asset, frame, words, lang):
    frame = image_load(f'collection/{frame}.webp').copy()
    x1, y1, x2, y2 = words
    frame[y1:y2, x1:x2] = frame[y1, x1]
    set_game_lang(lang)
    try:
        assert get_button(asset).match(frame)
        same = {sign for page in PAGES if asset in page for sign in page}
        for other in {sign for sign, _, _ in SIGNS} - {asset} - same:
            assert not get_button(other).match(frame)
    finally:
        set_game_lang('cn')


@pytest.mark.parametrize('assets, frames, serif', [
    ((LEVEL_PAGE_1, LEVEL_PAGE_2, LEVEL_PAGE_3),
     ('trial/jp_page_select_1', 'trial/jp_page_select_2', 'trial/jp_page_locked_3'), (582, 197, 698, 223)),
    # Level 3 was seen unlocked on CN only, the plant is the same one
    ((LEVEL_PAGE_1, LEVEL_PAGE_2, LEVEL_PAGE_3),
     ('trial/jp_page_select_1', 'trial/jp_page_current_2', 'trial/page_current_3'), (582, 197, 698, 223)),
    ((MAP_LEVEL_1, MAP_LEVEL_2, MAP_LEVEL_3),
     ('trial/jp_bigmap_level_1', 'map/jp_bigmap_100000', 'trial/jp_bigmap_level_3'), (60, 128, 97, 151)),
], ids=['page', 'page_unlocked', 'button'])
def test_jp_map_level_without_serif(assets, frames, serif):
    """The plant in the orb tells the level page, the name on the button of the big map is in one font everywhere"""
    set_game_lang('jp')
    try:
        for asset, frame in zip(assets, frames):
            image = image_load(f'collection/{frame}.webp').copy()
            x1, y1, x2, y2 = serif
            image[y1:y2, x1:x2] = image[y1, x1]
            assert [a for a in assets if get_button(a).match(image)] == [asset]
    finally:
        set_game_lang('cn')
