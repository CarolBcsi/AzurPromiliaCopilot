"""PL10113's radar tent overlaps 10194's, 9.8 pixels west of it. Its own tick is read all the same."""
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import wind_contact as contact
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.marker import completed_marker

FRAME = 'collection/explore/wind/lower_tent_ticked.webp'


def _frame():
    # 12-16 15:40, 18 m west of the sign; only the minimap is kept.
    return cv2.cvtColor(cv2.imread(FRAME), cv2.COLOR_BGR2RGB)


def _fix(position, local=True):
    return SimpleNamespace(position=position, local=local, plane=100000, similarity=.96, inlier=.69)


@pytest.mark.parametrize('dx, dz', [(0., 0.), (.5, 0.), (-.5, .3), (0., -.5)])
def test_the_ticked_tent_is_read_beside_the_pending_neighbour(dx, dz):
    fix = _fix((266.4 + dx, -315.7 + dz))
    assert completed_marker(_frame(), fix, minigame_spec(10113)) is True
    # The other one is open, but its leg is under the first
    assert completed_marker(_frame(), fix, minigame_spec(10194), scored=True) is None


def _ui(*looks):
    """`looks`: (image, fix) one after the other"""
    looks = iter(looks)
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.appear.return_value = ui.is_field_combat.return_value = False

    def loop(**kw):
        for ui.device.image, ui.minimap.update.return_value in looks:
            yield

    ui.loop.side_effect = loop
    return ui


def test_two_looks_have_to_agree():
    seen, blind = (_frame(), _fix((266.4, -315.7))), (np.zeros((720, 1280, 3), np.uint8), _fix((266.4, -315.7)))
    assert contact.read_lower_tick(_ui(seen, seen)) is True
    assert contact.read_lower_tick(_ui(seen)) is None
    assert contact.read_lower_tick(_ui(seen, blind, seen)) is None
    ui = _ui(blind, blind)
    assert contact.read_lower_tick(ui) is None
    ui._mg_diag.assert_called_once()


def test_no_read_without_a_view_of_the_tent():
    for fix in _fix((266.4, -315.7), local=False), _fix((282.3, -318.7)):
        # No sure place, and at the sign the tent sits under the arrow
        assert contact.read_lower_tick(_ui((_frame(), fix), (_frame(), fix))) is None
