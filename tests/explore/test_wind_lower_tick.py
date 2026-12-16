"""PL10113's radar tent overlaps 10194's: read the tick by comparing the two tents."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import wind_contact as contact

FRAME = 'collection/explore/wind/lower_tent_ticked.webp'


def _frame():
    # 12-16 15:40, 18 m west of the sign; only the minimap is kept.
    return cv2.cvtColor(cv2.imread(FRAME), cv2.COLOR_BGR2RGB)


def _fix(position, local=True):
    return SimpleNamespace(position=position, local=local, plane=100000, similarity=.96, inlier=.69)


@pytest.mark.parametrize('dx, dz', [(0., 0.), (.5, 0.), (-.5, .3), (0., -.5)])
def test_the_ticked_tent_is_read_beside_the_pending_neighbour(dx, dz):
    assert contact.tick_beside_neighbour(_frame(), _fix((266.4 + dx, -315.7 + dz))) is True


def test_no_read_without_a_view_of_both_tents():
    frame = _frame()
    assert contact.tick_beside_neighbour(frame, _fix((266.4, -315.7), local=False)) is None
    # At the sign the tents sit under the arrow.
    assert contact.tick_beside_neighbour(frame, _fix((282.3, -318.7))) is None
    assert contact.tick_beside_neighbour(np.zeros((720, 1280, 3), np.uint8), _fix((266.4, -315.7))) is None
