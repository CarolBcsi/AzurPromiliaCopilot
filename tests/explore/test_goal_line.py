"""Where the counters of the challenge HUD stand behind their words."""
import pytest

from tasks.explore.minigames import bowling, camps, escort, monument, race, stronghold, tiles
from tasks.explore.minigames.goal_line import counter_left
from tests.jp_util import jp  # noqa: F401


# The first digit as measured on screenshots of JP: 20042, 20202, 10307, 11021, 20127, 20208, 20385, 20400
@pytest.mark.parametrize('goal, circle, x', [
    ('qq_speed_circle_num', False, 134), ('transform_into_kibo_bowling_num', False, 150),
    ('puzzle_kibo_dulu_collection', False, 166), ('puzzle_stronghold_clean', True, 210),
    ('puzzle_stronghold_chest', True, 194), ('clean_monster', False, 214),
    ('puzzle_pressplate_challenge', False, 246), ('windmill_qibomax_num', True, 146),
    # Shrunk
    ('altar_organ_05', False, 290), ('windmill_qibomax_num_02', True, 231),
])
def test_the_counter_on_jp(goal, circle, x):
    assert abs(counter_left(goal, 'jp', circle) - x) <= 2


def test_the_areas_follow_the_language(jp):  # noqa: F811
    from module.base.lang import set_game_lang

    counters = {
        race.OCR_SEEDS: 134, bowling.OCR_BARRELS: 150, stronghold.OCR_STRONGHOLD_GROUPS: 210,
        stronghold.OCR_STRONGHOLD_TREASURE: 194, camps.OCR_WAVE_CURRENT: 214, tiles.OCR_TILE_COUNT: 246,
        escort.OCR_RESCUED: 146, escort.OCR_ESCORTED: 231, escort.OCR_HERD: 166, monument.OCR_MONUMENT_PROGRESS: 290,
    }
    on_jp = {ocr: ocr.area for ocr in counters}
    for ocr, x in counters.items():
        # 0 / 1 takes 36 px, 27 in a shrunk line. Of 0 / 3 the first number alone is read
        assert ocr.area[0] < x and ocr.area[2] >= x + (10 if ocr is camps.OCR_WAVE_CURRENT else 27), ocr.name
    set_game_lang('cn')
    assert all(ocr.area[2] < area[2] for ocr, area in on_jp.items())
    set_game_lang('jp')
    assert all(ocr.area == area for ocr, area in on_jp.items())
