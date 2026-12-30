"""Texts of the JP client in white over a picture that changes: Template.match_template_white, their letters only"""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env

from assets.dungeon.page.asset import MAIN_QUEST_CHECK
from assets.grow.kibo.asset import TEAM_CHECK
from assets.login.asset import LOGIN_START
from module.base.base import ModuleBase
from module.base.button import get_button, white_mask
from tests.jp_util import jp

pytestmark = pytest.mark.usefixtures(jp.__name__)


def jp_template(asset):
    return next(template for template in get_button(asset).templates if template.lang == 'jp')


def scene(asset, light):
    """
    Returns:
        np.ndarray: A screenshot with the letters of the template over a slope of light, brighter to the right or left
    """
    template = jp_template(asset)
    x1, y1, x2, y2 = template.area
    slope = np.linspace(*light, x2 - x1)[None, :, None]
    letters = cv2.dilate(white_mask(template.image, 170), np.ones((2, 2), np.uint8)) > 0
    image = np.zeros((720, 1280, 3), np.uint8)
    image[y1:y2, x1:x2] = np.where(letters[:, :, None], template.image, np.broadcast_to(slope, template.image.shape))
    return image


def shows(image, asset):
    main = ModuleBase.__new__(ModuleBase)
    main.interval_timer = {}
    main.device = SimpleNamespace(image=image, stuck_record_add=lambda button: None)
    return main.appear(asset)


@pytest.mark.parametrize('light', [(20, 200), (200, 20)])
@pytest.mark.parametrize('asset', [MAIN_QUEST_CHECK, TEAM_CHECK, LOGIN_START], ids=lambda asset: asset.name)
def test_any_picture_behind(asset, light):
    assert shows(scene(asset, light), asset)
    # The slope alone
    x1, y1, x2, y2 = jp_template(asset).area
    image = scene(asset, light)
    image[y1:y2, x1:x2] = image[y1:y1 + 1, x1:x2]
    assert not shows(image, asset)


@pytest.mark.parametrize('frame, asset', [
    # The panel of the squads lies over the title of 编成: the page is not to be taken for the one behind it
    ('kibo_skill/jp_squad_list_bottom', TEAM_CHECK), ('team/jp_quick_names', TEAM_CHECK),
    ('login/jp_resource_update', LOGIN_START), ('login/jp_download_failed', LOGIN_START),
    ('dungeon/jp_cleared_by_hand', MAIN_QUEST_CHECK)])
def test_other_pages(frame, asset):
    assert not shows(image_load(f'{env.PROJECT_ROOT}/collection/{frame}.webp'), asset)
