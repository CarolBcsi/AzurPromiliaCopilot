"""T05: the transformed-chick course HUD read on live frames."""
import pytest
from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.explore.minigames import chick
from tasks.map.world.world import DONE, FAILED


@image('explore/chick/seed_label_pale_rock.webp')
def test_course_is_active_with_a_pale_rock_behind_the_seed_label(main: UI):
    # 20011 12-19 15:18:21: 种子收集数 3/25 over a pale rock, the label template and its white text both
    # failed for 15 s; flight button, heading and restart row matched
    assert not chick._seed_label(main)
    assert chick._active(main)
    assert chick._score(main, 25) == 3


@image('explore/chick/seed_label_white_wall.webp')
def test_course_is_active_with_the_label_and_restart_row_over_white(main: UI):
    # 20011 12-19 16:32:22: a white wall behind 种子收集数 and a pale trunk behind 重新挑战, 0/25 for 15 s
    assert not chick._seed_label(main)
    assert chick._active(main)
    assert chick._score(main, 25) == 0


@image('explore/chick/hud_over_grass.webp')
def test_course_is_active_with_grass_behind_all_of_its_hud(main: UI):
    # 10104 12-25 14:45:45: label .73, heading .84 and restart row .72 for 40 s, a grass blade read as a 1 behind 0/19
    assert not chick._seed_label(main)
    assert chick._active(main)
    assert chick._score(main, 19) == 0
    assert chick._score(main, 18) is None


@pytest.mark.parametrize('text, total, count', (
    ('0/19', 19, 0), ('0/191', 19, 0), ('11/191', 19, 11), ('0118', 18, 0), ('17/18', 18, 17), ('20/19', 19, None),
    ('1/1919', 19, None), ('0/18', 19, None), ('/19', 19, None)))
def test_seeds_read_from_the_goal_row(text, total, count):
    assert chick._parse_seeds(text, total) == count



@pytest.mark.parametrize('best, claim, expected, stars', [
    # 12-19 20011: 22/25 (2★), two chests opened, collect_result FAILED (no gold): done, the 3★ pass comes back
    (22, FAILED, DONE, 2),
    (16, FAILED, DONE, 1),
    # 3★ needs the gold chest verified, else the claim is tried again on the next visit
    (25, FAILED, FAILED, None),
    (25, DONE, DONE, 3),
])
def test_a_course_played_to_its_end_is_done_with_its_stars(monkeypatch, best, claim, expected, stars):
    from types import SimpleNamespace

    from tasks.explore.minigames import rewards
    from tasks.explore.minigames.data import minigame_spec

    spec = minigame_spec(20011)
    ui = SimpleNamespace(_mg_stars=None, _mg_chests=None, chest_count=0)
    asked = []
    monkeypatch.setattr(rewards, 'collect_result', lambda _ui, _spec, gold: asked.append(gold) or claim)
    assert chick._claim_course_tier(ui, spec, best) == expected
    assert ui._mg_stars == stars and asked == [best >= 25]
    # Nobody saw the chests of the lower tiers: they are looked for later
    assert ui._mg_chests == (stars if claim == FAILED else None)
