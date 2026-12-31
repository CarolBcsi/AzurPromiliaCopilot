"""
Two pillars side by side on the board of 10215. 12-30 07:29 and 11:26, on film: the first went down, then she stood
1.3 m from the second already and still faced the first. The row 按压 and the blue light were the first one's, that was
the end of the round.
"""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.explore.minigames import monument, runner
from tasks.explore.minigames.altar import altar_board_plan, child_playable_spec
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk

CHILD = child_playable_spec(minigame_spec(10202), 10215)
FIRST, SECOND = (step['pos'] for step in altar_board_plan(CHILD)[:2])
# Where she came to stand at the first pillar, 11:26:00
BESIDE = 125.63, 279.73


class Pair:
    """
    She faces where she walked last. The row belongs to a pillar within 2.45 m in front of her, the one she faces most.
    The screen shows the light of the pillar the view looks at. No step leads through a pillar that is up.
    """
    def __init__(self, monkeypatch, place=BESIDE, stuck=None):
        self.up = {p[:2]: True for p in monument.MonumentSquare(None, CHILD).pillars}
        self.facing = bearing(place, FIRST)
        self.camera = 261.
        self.stuck, self.pressed, self.walks = stuck, [], []
        self.minimap = SimpleNamespace(position=place, update=lambda *_a, **_k: self.fix())
        self.device = SimpleNamespace(image=None, click=lambda _button: self.press())
        monkeypatch.setattr(monument, 'pillar_up', lambda _image, **_kw: self.light())
        monkeypatch.setattr(monument, 'walk_pulse', self.turn)
        monkeypatch.setattr(runner, 'find_safe_interact_row',
                            lambda _image, keywords: ('按压', '按压') if self.offered() else None)
        monkeypatch.setattr(type(runner.OCR_MG_INTERACT), 'detect_and_ocr', lambda _ocr, _image: self.rows())

    def fix(self):
        return SimpleNamespace(position=self.minimap.position, camera=self.camera)

    def gap(self, pillar):
        return math.dist(self.minimap.position, pillar)

    def aside(self, pillar, look):
        return abs(angle_diff(bearing(self.minimap.position, pillar), look))

    def offered(self):
        near = [p for p in self.up if self.gap(p) <= 2.45 and self.aside(p, self.facing) < 112]
        return min(near, key=lambda p: self.aside(p, self.facing), default=None)

    def rows(self):
        return [SimpleNamespace(ocr_text='按压')] * bool(self.offered())

    def light(self):
        seen = [p for p in self.up if self.gap(p) <= 3 and self.aside(p, self.camera) < 60]
        return self.up[min(seen, key=self.gap)] if seen else None

    def press(self):
        pillar = self.offered()
        self.pressed.append(pillar)
        self.up[pillar] = not self.up[pillar]

    def turn(self, _device, heading, _ms, **_kw):
        self.facing = (heading + self.camera + GotoController.CONE_OFFSET) % 360

    def camera_set(self, angle, threshold=0):
        self.camera = angle
        return True

    def _mg_move_to(self, _plane, point, threshold, **_kw):
        here, end = self.minimap.position, point[:2]
        if math.dist(here, end) <= threshold:
            return True
        for i in range(1, 21):
            step = tuple(a + (b - a) * i / 20 for a, b in zip(here, end))
            for pillar, up in self.up.items():
                assert not up or math.dist(step, pillar) > min(1.25, math.dist(here, pillar) - .05), (here, end)
        self.walks.append(end)
        if self.stuck:
            self.minimap.position = self.stuck
            return False
        self.minimap.position, self.facing = end, bearing(here, end)
        return True

    def _mg_settle(self, _seconds):
        pass

    def is_in_main(self):
        return True

    def loop(self, **_kw):
        for look in range(4):
            self.device.image = np.full(4, look)
            yield look


def _board(ui):
    board = type('Within', (monument.MonumentSquare,), dict(WITHIN=True, _active=lambda _self: True))(ui, CHILD)
    return board


def test_the_second_pillar_is_pressed_from_its_far_side(monkeypatch):
    ui = Pair(monkeypatch)
    board = _board(ui)
    assert board._toggle(FIRST) and board._toggle(SECOND)
    assert ui.pressed == [FIRST[:2], SECOND[:2]]
    assert not {FIRST, SECOND} & board.raised and len(board.raised) == 2
    assert ui.gap(SECOND[:2]) == pytest.approx(1.7, abs=.01) and ui.gap(FIRST[:2]) > 4
    assert ui.aside(SECOND[:2], ui.facing) < 5 and ui.aside(SECOND[:2], ui.camera) < 5


def test_it_is_raised_again_from_there_too(monkeypatch):
    # Step 14: she comes from the push over the place of the first pillar
    ui = Pair(monkeypatch, place=(124.84, 276.65))
    board = _board(ui)
    for pillar in (FIRST, SECOND):
        ui.up[pillar[:2]] = False
        board.raised.discard(pillar)
    assert board._toggle(SECOND)
    assert ui.pressed == [SECOND[:2]] and SECOND in board.raised


def test_a_walk_that_ends_between_the_two_presses_nothing(monkeypatch):
    ui = Pair(monkeypatch, stuck=(126.4, 280.))
    board = _board(ui)
    ui.up[FIRST[:2]] = False
    board.raised.discard(FIRST)
    assert not board._toggle(SECOND)
    assert not ui.pressed


def test_the_way_round_keeps_off_the_tablets_and_ends_where_it_should():
    board = _board(SimpleNamespace(minimap=SimpleNamespace(position=BESIDE)))
    end = board._side_stance(SECOND, board._twins(SECOND))
    way = monument.round_pillar(BESIDE, SECOND, end, board.tablets)
    assert math.dist(way[-1][:2], end[:2]) < .8
    assert min(math.dist(p[:2], b[:2]) for p in way for b in board.tablets) >= 1.5
    # From the far side already there is no way to go
    assert monument.round_pillar(end, SECOND, end, board.tablets) == ()
    # A stone on the one side: round by the other, on both: none
    other = monument.round_pillar(BESIDE, SECOND, end, [way[2]])
    assert other and way[2] not in other
    assert monument.round_pillar(BESIDE, SECOND, end, [way[2], other[2]]) == ()


def test_only_the_board_of_10215_has_such_a_pair():
    from tasks.explore.minigames.data import minigame_specs

    boards = [monument.MonumentSquare(None, spec) for spec in minigame_specs() if spec.type == 13]
    assert len(boards) == 9
    assert not [b.spec.id for b in boards if any(b._twins(p) for p in b.pillars)]
    board = _board(None)
    assert {p for p in board.pillars if board._twins(p)} == {FIRST, SECOND}


class Edge(Pair):
    """Step 14 on JP, 12-31 22:19:52: she stands on the ground below the board, only a hop leads up."""
    below = True

    def _mg_move_to(self, plane, point, threshold, **kw):
        if self.below:
            self.walks.append(point[:2])
            self.minimap.position = 124.21, 288.12
            return False
        return super()._mg_move_to(plane, point, threshold, **kw)

    def fix(self):
        return SimpleNamespace(position=self.minimap.position, camera=self.camera, local=True, similarity=.96,
                               inlier=.64)

    def turn(self, device, heading, ms, hop=False, **kw):
        super().turn(device, heading, ms, **kw)
        if hop:
            assert abs(angle_diff(self.facing, bearing(self.minimap.position, (123.66, 286.27)))) < 3
            self.hops += 1
            self.below = self.hops < self.needed
            self.minimap.position = 123.8, 286.9

    def nav_walk(self, plane):
        return load_walk(plane)

    def nav_height_here(self, _here):
        return None

    def is_field_combat(self):
        return False

    def appear(self, _button, **_kw):
        return False


@pytest.mark.parametrize('needed', [1, 9])
def test_from_below_the_edge_one_hop_leads_to_the_corner(monkeypatch, needed):
    ui = Edge(monkeypatch, place=(125.81, 288.07))
    ui.hops, ui.needed = 0, needed
    board = _board(ui)
    board.tablets = [(125.857, 286.133, 187.665), (141.207, 287.096, 187.665)]
    board.raised -= {FIRST, SECOND}
    ui.up[FIRST[:2]] = ui.up[SECOND[:2]] = False
    assert board._toggle(SECOND) is (needed == 1)
    assert ui.hops == 1 and ui.pressed == ([SECOND[:2]] if needed == 1 else [])


@pytest.mark.parametrize('ignored, moved, count', [(1, 0, 2), (9, 0, 2), (9, .5, 1), (0, 0, 1)])
def test_a_walk_without_a_step_is_tried_once_more(ignored, moved, count):
    # 12-31 22:57:14 on JP: the game waited for its server and did not take the stick
    walks = []

    def walk(_plane, point, **_kw):
        walks.append(point)
        x, z = ui.minimap.position
        ui.minimap.position = (x + moved, z) if len(walks) <= ignored else point[:2]
        return len(walks) > ignored

    ui = SimpleNamespace(minimap=SimpleNamespace(position=(126.36, 277.68)), _mg_move_to=walk, is_in_main=lambda: True)
    assert _board(ui)._walk((126., 278.7, 187.665)) is (ignored < 2)
    assert len(walks) == count


def test_what_glows_beside_the_pillar_ahead_does_not_count():
    # 12-31 23:22:33 on JP: the pillar was down, an orange glow behind the buttons at the right
    image = np.full((720, 1280, 3), 40, np.uint8)
    image[420:560, 380:640] = 40, 120, 255
    image[540:650, 930:1000] = 220, 120, 60
    assert monument.pillar_up(image) is True
    assert monument.pillar_up(image, ahead=True) is False
    # And one that is up is up, whatever is blue at the left
    image[420:560, 460:820] = 220, 120, 60
    assert monument.pillar_up(image, ahead=True) is True
    assert monument.pillar_up(np.zeros_like(image), ahead=True) is None


class Both(Pair):
    """12-31 23:53:15 on JP: both pillars within 3.5 m offer their row, the upper one is that of the farther pillar"""
    def near(self):
        return sorted((p for p in self.up if self.gap(p) <= 3.5), key=self.gap)

    def rows(self):
        return [SimpleNamespace(ocr_text='按压')] * len(self.near())

    def offered(self):
        return self.near()[-1] if self.near() else None


@pytest.mark.parametrize('stuck', [None, (126.33, 277.72)])
def test_of_two_rows_none_is_pressed_before_the_other_pillar_is_out_of_reach(monkeypatch, stuck):
    ui = Both(monkeypatch, place=(126.33, 277.72), stuck=stuck)
    board = _board(ui)
    assert board._toggle(FIRST) is (stuck is None)
    assert ui.pressed == ([FIRST[:2]] if stuck is None else [])
    if stuck is None:
        assert ui.gap(SECOND[:2]) > 4 and ui.aside(FIRST[:2], ui.camera) < 5


def test_the_low_sun_on_the_wet_floor_is_no_pillar_that_is_up():
    # 12-31 23:53:30 on JP, both were down
    image = np.full((720, 1280, 3), 40, np.uint8)
    image[430:640, 480:530] = 40, 120, 255
    image[430:640, 540:1000] = 230, 170, 145
    image[600:640, 540:580] = 220, 120, 60
    assert monument.pillar_up(image) is True and monument.pillar_up(image, ahead=True) is False
