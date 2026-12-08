"""Direct Alasio callers must obey the same matching contract as APC's Button."""
import numpy as np
import pytest
from alasio.assets.template import Template
from alasio.assets.template.template import MatchResult
from alasio.base.image.color import get_color, rgb2luma
from alasio.base.op import Area
from alasio.ext.cache import cached_property


@pytest.fixture
def sample():
    pattern = np.random.default_rng(6).integers(50, 180, size=(8, 10, 3), dtype=np.uint8)
    template = Template(area=(40, 35, 50, 43), color=tuple(get_color(pattern)))
    cached_property.set(template, 'image', pattern)
    screen = np.zeros((90, 100, 3), dtype=np.uint8)
    screen[38:46, 44:54] = pattern + 5
    return template, screen


@pytest.mark.parametrize('method', [
    'match_template', 'match_template_color', 'match_template_luma', 'match_template_luma_color', 'match',
])
@pytest.mark.parametrize('search', [None, 'full', (30, 25, 70, 65), (-70, -65, -30, -25)])
def test_search_returns_screen_coordinates_and_click_area(sample, method, search):
    template, screen = sample
    result = getattr(template, method)(screen, search=search)
    assert result, (result.error, result.similarity, result.colordiff)
    assert result.area == Area((44, 38, 54, 46))
    assert result.button == result.area
    assert tuple(result.move) == (4, 3)


@pytest.mark.parametrize('method', ['match_template_color', 'match_template_luma_color'])
def test_color_threshold_is_independent_of_similarity(sample, method):
    template, screen = sample
    template.colordiff = 8
    accepted = getattr(template, method)(screen)
    assert accepted
    assert accepted.similarity > 0.99
    assert 4 < accepted.colordiff < 6
    assert not getattr(template, method)(screen, colordiff=4)
    template.colordiff = 4
    assert not getattr(template, method)(screen)
    assert getattr(template, method)(screen, colordiff=8)


def test_color_only_needs_rgb_image_not_template_file():
    template = Template(area=(30, 30, 40, 40), color=(100, 110, 120))
    screen = np.full((80, 80, 3), (105, 115, 125), dtype=np.uint8)
    result = template.match_color(screen)
    assert result
    assert result.colordiff == pytest.approx(5)
    assert not template.match_color(screen, colordiff=4)
    assert template.match_color(screen[:, :, 0]).error == MatchResult.ERROR_IMAGE_NOT_RGB


def test_luma_accepts_grayscale_screenshot_and_rgb_template(sample):
    template, screen = sample
    assert template.match_template_luma(rgb2luma(screen))


def test_explicit_click_area_moves_with_match(sample):
    template, screen = sample
    template.button = Area((35, 30, 55, 48))
    result = template.match(screen)
    assert result
    assert result.button == Area((39, 33, 59, 51))
