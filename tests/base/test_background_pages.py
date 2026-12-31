"""Pages and signs whose background changes, on dark, light and busy ones (12-31)."""
import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load

from assets.kibo.catch.asset import STARLINK_SUCCESS
from assets.kiboduel.asset import DUEL_MAP_CHECK
from assets.login.asset import LOGIN_START
from dev_tools.background_check import SCENES, full_screen
from module.base.button import get_button
from tasks.chest.indicator import ChestIndicator
from tasks.explore.minigames.camp_chest import linked_lid


def match(asset, picture):
    return bool(get_button(asset).match(image_load(f'collection/{picture}')))


@pytest.mark.parametrize('asset,picture,found', [
    # The label lay over a bright sky when it was cut: 0.51 to 0.83 on the 13 other title pages
    (LOGIN_START, 'login/title.webp', True),
    (LOGIN_START, 'login/title_2.webp', True),
    (LOGIN_START, 'login/resource_update.webp', False),
    (LOGIN_START, 'login/update_restart.webp', False),
    (LOGIN_START, 'base/world_day.webp', False),
    # 12-24 07:09 and 08:32: a panel over the green map of 新芽山谷 and of 夏露露村, the map was not known, 27 taps at a
    # covered arrow. The pages with VS in place of the compass have the same words
    (DUEL_MAP_CHECK, 'kiboduel/map_areas.webp', True),
    (DUEL_MAP_CHECK, 'kiboduel/map_floris.webp', True),
    (DUEL_MAP_CHECK, 'kiboduel/map_sprout_done.webp', True),
    (DUEL_MAP_CHECK, 'kiboduel/map_tier1.webp', True),
    (DUEL_MAP_CHECK, 'kiboduel/map_village_closed.webp', True),
    (DUEL_MAP_CHECK, 'kiboduel/region_claim.webp', True),
    (DUEL_MAP_CHECK, 'kiboduel/prep_ready.webp', False),
    (DUEL_MAP_CHECK, 'kiboduel/prep_team_short.webp', False),
    (DUEL_MAP_CHECK, 'kiboduel/center.webp', False),
    (DUEL_MAP_CHECK, 'map/bigmap/open.webp', False),
    # The word moves and is see-through
    (STARLINK_SUCCESS, 'kibo/starlink_banner_in_mode2.webp', True),
    (STARLINK_SUCCESS, 'kibo/starlink_banner_062947.webp', True),
    (STARLINK_SUCCESS, 'kibo/starlink_banner_064918.webp', True),
    (STARLINK_SUCCESS, 'kibo/starlink_bright.webp', False),
    (STARLINK_SUCCESS, 'kibo/starlink_day.webp', False),
    (STARLINK_SUCCESS, 'kibo/starlink_night.webp', False),
    (STARLINK_SUCCESS, 'kibo/starlink_never_caught.webp', False),
])
def test_found_on_every_background(asset, picture, found):
    assert match(asset, picture) is found


def chains(image, light):
    """A ring of thin links round a chest at (640, 400), as wide as from 2 m, a few of them glittering."""
    gold = tuple(int(c * light) for c in (250, 186, 36))
    for turn in range(0, 360, 12):
        x = round(640 + 170 * np.cos(np.radians(turn)))
        y = round(400 + 60 * np.sin(np.radians(turn)))
        cv2.ellipse(image, (x, y), (13, 7), turn + 90, 0, 360, gold, 3)
    for x in (480, 640, 800):
        cv2.circle(image, (x, 460), 4, (255, 200, 50), -1)
    return image


@pytest.mark.parametrize('light', [.72, 1.])
@pytest.mark.parametrize('scene', SCENES)
def test_the_chains_of_a_sealed_chest_are_seen_on_any_scene(scene, light):
    bare = full_screen(scene).copy()
    for distance in (1, 2):
        icon = ChestIndicator((640, 400), distance, '')
        assert not linked_lid(bare, icon)
        assert linked_lid(chains(bare.copy(), light), icon)


def test_a_wheat_field_and_quest_text_are_no_chains():
    icon = ChestIndicator((640, 400), 2, '')
    # Ripe wheat: the same gold, in one piece
    field = np.full((720, 1280, 3), 60, np.uint8)
    field[300:640] = (236, 180, 44)
    assert not linked_lid(field, icon)
    # Autumn leaves and lamps are redder
    leaves = chains(np.full((720, 1280, 3), 60, np.uint8), 1.)
    leaves[..., 1] = np.where(leaves[..., 0] > 150, leaves[..., 1] // 2, leaves[..., 1])
    assert not linked_lid(leaves, icon)
    # A tree in autumn: thin enough, but all over the view
    tree = np.full((720, 1280, 3), 60, np.uint8)
    for x in range(355, 925, 16):
        tree[230:570, x:x + 7] = (255, 200, 50)
    assert not linked_lid(tree, icon)
    # The yellow lines of the tracker are at the left of it only
    text = np.full((720, 1280, 3), 60, np.uint8)
    for y in (300, 330, 360):
        cv2.putText(text, 'to be continued', (365, y), cv2.FONT_HERSHEY_SIMPLEX, .8, (250, 186, 36), 2)
    text[:, 620:] = 60
    assert not linked_lid(text, icon)
