"""
Recognition that does not depend on what is behind the thing: dev_tools/background_check.py and its list, and the
matching of white glyphs. How to choose the way is in docs/DEVELOPMENT.md, 按背景选识别方法.
"""
import re
import subprocess
import sys

import cv2
import numpy as np
import pytest
from alasio.assets.template import Asset, Template
from alasio.base.image.color import get_color
from alasio.base.image.imfile import image_load
from alasio.ext import env

from assets.abyss.combat.asset import ABYSS_APPROACH, ABYSS_GOAL
from assets.base.page.asset import MAIN_GOTO_MENU, MENU_BACK, MENU_CLOSE
from assets.combat.state.asset import COMBAT_GOAL
from assets.dungeon.page.asset import MAIN_QUEST_CHECK
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from assets.grow.character.asset import CHARACTER_CHECK, TEAM_BADGE_3
from assets.grow.kibo.asset import FEED_CHECK
from assets.home.scene.asset import BUILD_CHECK
from assets.kibo_grow.asset import TRAIN_HELP
from assets.map.bigmap.asset import BIGMAP_PLANE_200000
from assets.story.asset import STORY_NEXT
from dev_tools.background_check import (
    DETECTOR_KINDS, SCENES, TEMPLATE_KINDS, WEAK_KINDS, check_template, compare, detectors_of, full_screen,
    iter_templates, read_list, report)
from module.base.button import TemplateState, get_button, least_channel

# Weak spots on the list, 273 on 12-31, and room for branches that are merged together. Lower it when the list gets
# shorter, never raise it: match_template_luma_glyph for white text and icons over a scene, a case in CASES for a
# detector
WEAK_MAX = 293


def picture(name):
    return image_load(f'{env.PROJECT_ROOT}/collection/{name}.webp')


def test_nothing_new_depends_on_the_background():
    text = report(*compare())
    assert not text, f'\n{text}'


def test_the_list_only_gets_shorter():
    known = read_list()
    assert {kind for kind, _, _ in known.values()} <= {*TEMPLATE_KINDS, *DETECTOR_KINDS}
    weak = sum(kind in WEAK_KINDS for kind, _, _ in known.values())
    assert weak <= WEAK_MAX, (
        f'dev_tools/background_list.txt 里 weak、once、scene 的行有 {weak} 条，最多 {WEAK_MAX} 条：'
        f'先把几个改成 match_template_luma_glyph，或者在 CASES 里加一条，不要调高这个数')


def test_a_gap_is_between_its_two_numbers():
    states = {state.key: state for state in iter_templates()}
    for name, (kind, _, note) in read_list().items():
        if kind == 'gap':
            numbers = re.search(r'from ([\d.]+) on, anything else up to ([\d.]+)', note)
            assert numbers, name
            real, other = map(float, numbers.groups())
            assert other < states[name].similarity <= real, name


def test_what_to_do_is_told_at_once():
    assert report({}, set()) == ''
    # A new template and a function: the lines as they have to be on the list
    text = report({'base/page/NEW': 'lost: sky 0.10', 'tasks/x.py:seen': 'no case in CASES'}, set())
    assert 'once base/page/NEW 原因' in text and 'scene tasks/x.py:seen 原因' in text
    assert 'dev_tools/background_list.txt' in text
    # Renamed: one line to change, not one to add and one to drop
    text = report({'tasks/x.py:seen': 'no case in CASES'}, {'tasks/x.py:looks'})
    assert text == '改名: 把 tasks/x.py:looks 那一行的名字改成 tasks/x.py:seen'
    # One dropped and two new in the file: which one it became is not known
    text = report({'tasks/x.py:a': '', 'tasks/x.py:b': ''}, {'tasks/x.py:looks'})
    assert '改名' not in text and '--write' in text and 'tasks/x.py:looks' in text


def test_the_check_finds_them():
    # A scene cut into the template is lost on every other one, and tells so
    assert not all(found for found, _, _ in check_template(get_button(STORY_NEXT).templates[0]).values())
    assert all(found and not ghost for found, _, ghost in check_template(get_button(MENU_CLOSE).templates[0]).values())
    assert detectors_of(
        'import numpy as np\n'
        'def seen(image):\n    return int((image.min(axis=2) >= 200).sum()) > 30\n'
        'def text(image):\n    return image.shape\n'
        'class Page:\n    def row(self):\n        return cv2.inRange(self.image, 1, 2).mean() > 3\n'
    ) == ['seen', 'Page.row']
    # If it is another picture than the last one: nothing is looked for
    assert detectors_of(
        'import cv2\ndef fresh(view, last):\n'
        '    return np.count_nonzero(cv2.absdiff(view, last).max(axis=2) > 20) >= 8\n') == []


@pytest.fixture
def letters():
    """
    Returns:
        TemplateState: White letters, cut on a dark page
    """
    image = np.full((26, 90, 3), 25, np.uint8)
    cv2.putText(image, 'Quest', (6, 19), cv2.FONT_HERSHEY_SIMPLEX, .7, (250, 250, 250), 2, cv2.LINE_AA)
    asset = Asset(path='assets/x', name='LETTERS', match=Template.match_template_luma_glyph,
                  template=lambda: (Template(area=(40, 30, 130, 56), color=tuple(get_color(image))),))
    state = TemplateState(asset, asset._template_lambda()[0])
    state._image = image
    return state


def drawn(background, light=250):
    image = background.copy()
    cv2.putText(image, 'Quest', (46 + 4, 49 + 3), cv2.FONT_HERSHEY_SIMPLEX, .7, (light,) * 3, 2, cv2.LINE_AA)
    return image


@pytest.mark.parametrize('name', SCENES)
def test_glyph_on_any_scene(letters, name):
    background = full_screen(name)
    result = letters.match(drawn(background))
    assert letters.method == 'match_template_luma_glyph'
    assert result and tuple(result.move) == (4, 3), result.similarity
    assert not letters.match(background)


def test_glyph_on_a_pale_sky(letters):
    # As light as white to a threshold, the letters still stand out of it
    sky = np.full((90, 200, 3), 228, np.uint8)
    image = drawn(sky)
    assert not letters.match_template_white(image)
    assert letters.match_template_glyph(image)
    # Dimmed under a guide there is no white left, its shape is still there
    dimmed = drawn(np.full((90, 200, 3), 25, np.uint8)) // 3
    assert not letters.match_template_glyph(dimmed)
    assert letters.match(dimmed)


def test_glyph_needs_contrast(letters):
    # The same shape so faint that it may be anything of a cloud
    faint = np.full((90, 200, 3), 228, np.uint8)
    assert letters.match_template_glyph(drawn(faint, light=250))
    assert not letters.match_template_glyph(drawn(faint, light=234))
    assert not letters.match_template_glyph(faint)
    # Nothing as light as the letters, and a search area smaller than them
    assert not letters.match_template_glyph(np.zeros((90, 200, 3), np.uint8))
    assert not letters.match_template_glyph(faint, search=(0, 0, 20, 20))


def test_a_lower_similarity_is_for_the_background(letters, monkeypatch):
    # Asked for by many callers for the scene in the template. A glyph half like it is another one
    image = np.full((90, 200, 3), 228, np.uint8)
    cv2.putText(image, 'Guess', (46, 49), cv2.FONT_HERSHEY_SIMPLEX, .7, (250,) * 3, 2, cv2.LINE_AA)
    monkeypatch.setattr(letters, 'match_template', lambda *args, **kwargs: letters._false(similarity=0.))
    assert .6 < letters.match_template_glyph(image, similarity=0).similarity < .85
    assert not letters.match(image, similarity=.6)
    assert letters.match(drawn(np.full((90, 200, 3), 228, np.uint8)), similarity=.6)


def test_assets_alone():
    # python -m module.config.gen came to an asset.py before module.base.button, 12-30
    subprocess.run([sys.executable, '-c', 'import assets.base.page.asset'], cwd=env.PROJECT_ROOT, check=True)


def test_least_channel():
    image = np.random.default_rng(1).integers(0, 256, (20, 30, 3), dtype=np.uint8)
    assert (least_channel(image) == image.min(axis=2)).all()


# Not seen before match_template_luma_glyph, or with 0.85 for text with an outline of its own
@pytest.mark.parametrize('asset, name', [
    (MENU_BACK, 'crisis/catalog_tier3'), (MENU_BACK, 'kiboduel/map_sprout_done'),
    (MAIN_GOTO_MENU, 'stroll/scan_glow_ride'), (ABYSS_GOAL, 'explore/herd/grass_heading'),
    (MG_SUBMAP_CHALLENGE_CHECK, 'explore/chick/hud_over_grass'), (BUILD_CHECK, 'home/scene_build_sky'),
    (ABYSS_APPROACH, 'combat/weapon_approach'), (MG_SUBMAP_RESTART, 'explore/chick/hud_over_grass'),
    (MAIN_QUEST_CHECK, 'dungeon/main_quest_chapter4_locked'), (TRAIN_HELP, 'abyss/stages'),
    (TEAM_BADGE_3, 'affinity/jp_run_0005'), (BIGMAP_PLANE_200000, 'kiboduel/map_village_closed'),
], ids=lambda value: value if isinstance(value, str) else value.name)
def test_real_pages(asset, name):
    assert get_button(asset).match(picture(name))


@pytest.mark.parametrize('name', ['base/world_night', 'base/jp_loading_sky', 'map/control/hud_on_foot_flowers'])
def test_real_pages_without_them(name):
    image = picture(name)
    for asset in (MENU_BACK, MENU_CLOSE, CHARACTER_CHECK, FEED_CHECK, BUILD_CHECK, ABYSS_GOAL, COMBAT_GOAL,
                  ABYSS_APPROACH, MG_SUBMAP_RESTART, MAIN_QUEST_CHECK, TRAIN_HELP, TEAM_BADGE_3, BIGMAP_PLANE_200000):
        assert not get_button(asset).match(image), asset.name
