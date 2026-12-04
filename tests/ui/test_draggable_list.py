import numpy as np
import pytest

from module.base.base import ModuleBase
from module.config.config import Config
from module.ui.draggable_list import DragList
from tests.sim import SimList

VIEW = (600, 120, 1000, 560)


def module(device):
    return ModuleBase(Config('template'), device=device)


def red_in_view(main, area=VIEW):
    """The marker row of SimList is whole in view: a full line of red pixels at the top and the bottom"""
    x1, y1, x2, y2 = area
    image = main.device.image[y1:y2, x1:x2].astype(int)
    red = (image[..., 0] > 200) & (image[..., 1] < 50)
    rows = np.where(red.all(axis=1))[0]
    if len(rows) >= 60 and rows[0] > 0 and rows[-1] < (y2 - y1) - 1:
        return int(rows[0] + y1)
    return None


class TestDrag:
    def test_drag_points(self):
        rows = DragList('LIST', area=VIEW)
        for _ in range(50):
            (x1, y1), (x2, y2) = rows.drag_points(forward=True)
            assert VIEW[0] <= x1 <= VIEW[2] and VIEW[1] <= y1 <= VIEW[3]
            assert VIEW[1] <= y2 <= VIEW[3]
            # Up by 65-85 % of the height, to see the rows below
            assert 0.65 * 440 - 1 <= y1 - y2 <= 0.85 * 440 + 1
            assert x1 == x2
        (_, y1), (_, y2) = rows.drag_points(forward=False)
        assert y2 > y1

    def test_drag_area_and_vector(self):
        # A grid that only moves from a gap between two columns, by about one row
        rows = DragList('GRID', area=(60, 170, 530, 610), drag_vector=(0.5, 0.6), drag_area=(360, 250, 376, 590))
        for _ in range(50):
            (x1, y1), (x2, y2) = rows.drag_points()
            assert 360 <= x1 <= 376 and 360 <= x2 <= 376
            assert 250 <= min(y1, y2) and max(y1, y2) <= 590
            assert 0.5 * 440 - 1 <= y1 - y2 <= 0.6 * 440 + 1

    def test_horizontal(self):
        rows = DragList('STRIP', area=(100, 500, 1100, 600), direction='right')
        (x1, y1), (x2, y2) = rows.drag_points(forward=True)
        # The finger goes left to see the cells on the right
        assert x2 < x1 and y1 == y2
        with pytest.raises(ValueError):
            DragList('LIST', area=VIEW, direction='forward')

    def test_moved_and_end(self, clock):
        device = SimList(clock, view=VIEW)
        main = module(device)
        rows = DragList('LIST', area=VIEW)
        assert rows.drag(main)
        assert device.offset > 0
        # A drag that moved the list leaves the click record
        assert device.records_removed == ['LIST_DRAG']
        device.offset = 0
        main.device.screenshot()
        # At the start, a drag back does not move it and stays in the click record
        device.records_removed.clear()
        assert not rows.drag(main, forward=False)
        assert device.records_removed == []


class TestInsight:
    def test_find(self, clock):
        device = SimList(clock, view=VIEW, marker=13)
        main = module(device)
        rows = DragList('LIST', area=VIEW)
        found = rows.insight(main, find=lambda: red_in_view(main))
        assert found is not None
        # The red band of the row, 10 px inside it, is whole in view
        assert device.row_in_view(13, margin=10)
        moves = len(device.drags)
        # Found on the current screen: no drag
        assert rows.insight(main, find=lambda: red_in_view(main)) == found
        assert len(device.drags) == moves

    def test_end_of_list(self, clock):
        device = SimList(clock, view=VIEW)
        main = module(device)
        rows = DragList('LIST', area=VIEW)
        calls = 0

        def find():
            nonlocal calls
            calls += 1
            return None

        assert rows.insight(main, find=find) is None
        assert device.offset == device.max_offset
        # Stops after 2 consecutive non-moving drags and never re-runs find() on an unmoved view
        moving = len(device.drags) - 2
        assert moving >= 3
        assert len(device.records_removed) == moving
        assert calls == moving + 1

    def test_back_and_start(self, clock):
        device = SimList(clock, view=VIEW, marker=1)
        main = module(device)
        device.offset = device.max_offset
        main.device.screenshot()
        rows = DragList('LIST', area=VIEW)
        assert rows.insight(main, find=lambda: red_in_view(main), forward=False) is not None
        assert device.row_in_view(1, margin=10)
        rows.drag_to_start(main)
        assert device.offset == 0
