"""Verify the distant objective above PL20386's eastern approach, never an action row."""
import math
import re

from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def tree_read(image, here, camera, row):
    """Only request a stationary reread at the first corner. Never accept this row."""
    # 01:18:30: a 96x103 patch of foliage at the right boundary of
    # OCR_MG_INTERACT produced a single low-confidence character.
    if (getattr(image, 'shape', None) != (720, 1280, 3) or camera is None
            or not math.dist(here, (756.54, -149.74)) <= .2 or not abs(angle_diff(camera, 355.)) <= 4.
            or row.ocr_text != '柔' or not .4 <= getattr(row, 'score', 0.) < .7
            or not hasattr(row, 'box') or math.dist(row.box, (898, 190, 994, 293)) > 8.):
        return False
    template = get_button(MG_NEST_DISTANCE_STAR).templates[0]
    star = template.match_template(image, search=(695, 210, 748, 252), similarity=.91)
    return bool(star and math.dist(star.area.center(), (721, 232)) <= 5.
                and template.match_template_white(image, search=star.area, threshold=195, similarity=.72))


def east_pin(image, spec, here, camera, row):
    """16:30:04: the same 1207m moved from x856 to x912 as the first turn ended at 335.7°."""
    if (game_lang() != 'cn' or spec.id != 20386 or spec.plane != 101000 or spec.type != 13
            or spec != minigame_spec(20386) or getattr(image, 'shape', None) != (720, 1280, 3)
            or not 755. <= here[0] <= 757.75 or not -150.2 <= here[1] <= -143.5
            or camera is None or not abs(angle_diff(camera, 335.7)) <= 6.):
        return False
    x, y = row.center
    if (not 906 <= x <= 950 or not 259 <= y <= 275 or not getattr(row, 'score', 0.) >= .95
            or not re.fullmatch(r'12[0-1][0-9]m', row.ocr_text or '') or not hasattr(row, 'box')):
        return False
    if x > 938:
        # 21:29:31–34: departure at (755.66,-149.68), 1207m centred
        # at (943,267) with the star at (942,234). Along the east path
        # a fixed marker's range cannot change faster than our displacement.
        travel = math.dist(here, (755.66, -149.68))
        if (abs(angle_diff(camera, 335.)) > 3. or abs(y - 267) > 4 or row.score < .98
                or abs(int(row.ocr_text[:-1]) - 1207) > travel + .85):
            return False
    left, top, right, bottom = row.box
    if (not 45 <= right - left <= 59 or not 17 <= bottom - top <= 28 or bottom >= 290
            or math.dist((x, y), ((left + right) / 2, (top + bottom) / 2)) > 1.):
        return False
    # The compass star was at (911,233), 34 px above the distance. Use
    # both the complete star and its white highlights on the same patch.
    template = get_button(MG_NEST_DISTANCE_STAR).templates[0]
    star = template.match_template(image, search=(x-20, y-54, x+20, y-14), similarity=.91)
    if not star or math.dist(star.area.center(), (x, y-34)) > 3.:
        return False
    return bool(template.match_template_white(image, search=star.area, threshold=195, similarity=.72))
