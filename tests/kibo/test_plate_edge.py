"""Plates that were cut off or left out where they stood, on the film of 20268 (12-28)"""
import math

import numpy as np
from alasio.base.image.imfile import image_load

from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from module.base.button import get_button
from module.base.lang import game_lang, set_game_lang
from tasks.explore.minigames import mole
from tasks.kibo.plate import guard_levels

# Of the eight in the picture: the one at the left edge, and the one in the area of the quest tracker
EDGE, TRACKER = (5, (53, 354)), (6, (236, 291))


def screen(n, place):
    sheet = image_load('collection/kibo/plate_ring.webp')
    (x, y), (row, column) = place, divmod(n, 4)
    left = max(x - 80, 0)
    image = np.full((720, 1280, 3), 60, np.uint8)
    image[y - 45:y + 45, left:left + 160] = sheet[90 * row:90 * row + 90, 160 * column:160 * column + 160]
    return image


def test_a_plate_at_the_left_edge_is_told():
    image = screen(*EDGE)
    assert not guard_levels(image, area=mole.PLATE_BAND, tracker=False)
    found = mole._plates_near(image)
    assert len(found) == 1 and math.dist(found[0].icon, EDGE[1]) < 6


def test_a_plate_where_the_tracker_stands_is_told_in_a_round():
    image = screen(*TRACKER)
    # Anywhere else the text of a quest may name a level there
    assert not guard_levels(image, area=mole.PLATE_BAND)
    found = mole._plates_near(image)
    assert len(found) == 1 and math.dist(found[0].icon, TRACKER[1]) < 6


def test_the_goals_of_a_challenge_reach_lower_on_jp():
    image = screen(TRACKER[0], (193, 313))
    before = game_lang()
    try:
        assert set_game_lang('cn') is None and guard_levels(image, area=mole.PLATE_BAND)
        # The plate of a kibo may stand there, but for the time of a challenge
        assert set_game_lang('jp') is None and guard_levels(image, area=mole.PLATE_BAND)
        title = next(t for t in get_button(MG_SUBMAP_CHALLENGE_CHECK).templates if t.lang == 'jp')
        x1, y1, x2, y2 = title.area
        image[y1:y2, x1:x2] = title.image
        assert not guard_levels(image, area=mole.PLATE_BAND)
        assert set_game_lang('cn') is None and guard_levels(image, area=mole.PLATE_BAND)
    finally:
        set_game_lang(before)
