"""T05: the transformed-chick course HUD read on live frames."""
from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.explore.minigames import chick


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
