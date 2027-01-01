"""The solvers know the CN words of the interact column alone, a JP row reaches them as one of these."""
import math
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from dev_tools.background_check import SCENES, full_screen
from module.base.lang import game_lang, set_game_lang
from module.base.words import has_word, row_word
from module.ocr.ocr import BoxedResult, Ocr
from tasks.explore.minigames import altar, monument
from tasks.explore.minigames.action_rows import ActionRows, in_cn
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT

IMAGE = np.zeros((720, 1280, 3), np.uint8)


@pytest.fixture
def jp():
    before = game_lang()
    set_game_lang('jp')
    yield
    set_game_lang(before)


def _screen(monkeypatch, *rows):
    rows = [BoxedResult(box, text, .97) for text, box in rows]
    monkeypatch.setattr(Ocr, 'detect_and_ocr', lambda self, image, direct_ocr=False: rows)
    return rows


@pytest.mark.parametrize('text, right, word, center', [
    ('開く', 829, '开启', 808), ('調べる', 845, '调查', 808), ('話しかける', 877, '对话', 808),
    ('修復する', 861, '修复', 808), ('コンテンツ解放', 908, '开启玩法', 824),
    ('ソザンカのはしごを撤去', 970, '拆除祖赞卡之梯', 848),
])
def test_a_jp_row_is_the_cn_word_at_the_cn_place(monkeypatch, jp, text, right, word, center):
    _screen(monkeypatch, (text, (788, 352, right, 377)))
    row, = OCR_MG_INTERACT.detect_and_ocr(IMAGE)
    assert row.ocr_text == word and row.score == .97
    assert row.center == pytest.approx((center, 364), abs=2)


def test_what_is_no_action_stays_as_read_and_cn_is_untouched(monkeypatch, jp):
    rows = _screen(monkeypatch, ('挑戦開始', (776, 350, 880, 378)), ('1141m', (930, 210, 980, 230)),
                   ('押す', (776, 400, 840, 428)))
    assert [r.ocr_text for r in OCR_MG_INTERACT.detect_and_ocr(IMAGE)] == ['挑戦開始', '1141m', '押す']
    set_game_lang('cn')
    assert OCR_MG_INTERACT.detect_and_ocr(IMAGE) is rows


def test_a_row_the_board_can_not_tell_is_none_of_both(monkeypatch, jp):
    reader = ActionRows((730, 190, 995, 545))
    reader.push_or_press = lambda count: [None] * count
    _screen(monkeypatch, ('押す', (776, 350, 840, 378)))
    row, = reader.detect_and_ocr(IMAGE)
    assert row_word(row.ocr_text, ('推动', '按压')) is None and not has_word(row.ocr_text, '推动')


def test_the_board_tells_the_rows_that_read_the_same(monkeypatch, jp):
    reader = ActionRows((730, 190, 995, 545))
    reader.push_or_press = lambda count: ['按压', '推动'][:count]
    # OCR does not give the rows from the top at all times
    _screen(monkeypatch, ('押す', (776, 400, 840, 428)), ('押す', (776, 350, 840, 378)))
    assert [r.ocr_text for r in reader.detect_and_ocr(IMAGE)] == ['推动', '按压']


@pytest.mark.parametrize('text, row', [
    ('押', True), ('押15m', True), ('押す9m', True), ('押 14 m', True), ('押して解放', False), ('15m', False),
])
def test_a_row_under_the_distance_of_the_tracked_goal(monkeypatch, jp, text, row):
    # 10202 01-01 00:26:35: read so for 11 s, she stood right before the tablet
    reader = ActionRows((730, 190, 995, 545))
    _screen(monkeypatch, (text, (776, 350, 840, 378)))
    # Nowhere else but on a board
    assert reader.detect_and_ocr(IMAGE)[0].ocr_text == text
    reader.push_or_press = lambda count: ['推动'] * count
    assert (reader.detect_and_ocr(IMAGE)[0].ocr_text == '推动') is row


T, P = '推动', '按压'


@pytest.mark.parametrize('here, count, outlined, words', [
    # One tablet at (0, 1) and one pillar at (0, 4.5). Only one kind near enough: no outline is needed
    ((0., 0.), 1, None, [T]), ((0., 5.), 1, None, [P]),
    # Both near: the outline tells the first row, the other one follows
    ((0., 1.5), 2, P, [P, T]), ((0., 1.5), 2, T, [T, P]), ((0., 1.5), 2, None, [None, None]),
    # One row: the outline, else the one that is sure to have a row
    ((0., 1.5), 1, P, [P]), ((0., 1.5), 1, None, [T]), ((0., 3.), 1, None, [None]), ((0., 3.4), 1, None, [P]),
    # More rows than there are objects
    ((0., 1.5), 3, T, [None] * 3), ((0., 9.), 1, P, [None]),
])
def test_which_rows_a_tablet_and_a_pillar_have(here, count, outlined, words):
    assert monument.which_actions(here, [(0., 1., 0.)], [(0., 4.5, 0.)], count, outlined) == words


def test_the_row_behind_the_first_of_two_pillars():
    near = (0., 0.), [(0., 1.5, 0.)], [(1.5, 0., 0.), (0., -1.5, 0.)]
    assert monument.which_actions(*near, 2, T) == [T, P]
    assert monument.which_actions(*near, 3, T) == [T, P, P]
    # The second one can be the other pillar as well as the tablet
    assert monument.which_actions(*near, 2, P) == [P, None]


def _drawn(*lines, scene=None):
    image = np.full((720, 1280, 3), 70, np.uint8) if scene is None else full_screen(scene).copy()
    for line in lines:
        cv2.polylines(image, [np.array(line, np.int32)], False, (255, 255, 255), 2)
    # The rows and the ring of a skill are always there
    image[322:358, 733:930] = image[372:407, 733:930] = 240
    cv2.circle(image, (970, 400), 38, (255, 255, 255), 5)
    cv2.circle(image, (901, 583), 38, (255, 255, 255), 5)
    return image


# As on the screen at 10215 JP 12-31 20:45, 1.6 m before the tablet with the raised pillar on the right
TABLET = [(560, 217), (522, 254), (527, 438), (556, 465)], [(745, 217), (778, 254), (771, 436), (742, 468)]
PILLAR = [(780, 455), (836, 458), (862, 418), (1060, 430), (1200, 520), (1280, 610)],


@pytest.mark.parametrize('scene', [None, *SCENES])
def test_the_outline_of_the_object_of_the_first_row(scene):
    assert monument.outlined_object(_drawn(*TABLET, scene=scene)) == T
    assert monument.outlined_object(_drawn(*PILLAR, scene=scene)) == P
    assert monument.outlined_object(_drawn(scene=scene)) is None


def test_the_upright_edge_of_a_pillar_seen_from_below_the_board():
    image = _drawn([(380, 636), (380, 575), (470, 455), (745, 455), (775, 500), (775, 556)])
    assert monument.outlined_object(image) == P


def test_the_outline_of_a_tablet_that_is_half_covered():
    # 10215 JP 12-31 21:30: only its bottom and the right side above two rows were left, and it was told as a pillar
    image = _drawn([(689, 217), (792, 217), (823, 252), (820, 440), (784, 458), (674, 456)])
    image[200:480, 440:680] = 70
    assert monument.outlined_object(image, 2) == T


def test_the_outline_behind_the_dots_of_her_kibo():
    # 10215 JP 12-31 23:06:46: the tablet was told as a pillar, and the pillar was pressed
    def dotted(image):
        image = image.copy()
        image[np.indices(image.shape[:2]).sum(axis=0) % 2 == 0] = 160
        return image

    assert monument.outlined_object(dotted(_drawn(*TABLET))) == T
    # Nothing but the sides of a tablet is sure then
    assert monument.outlined_object(dotted(_drawn(*PILLAR))) is None
    assert monument.outlined_object(dotted(_drawn())) is None
    # A line that ends at the edge of the area is not longer for that
    assert monument.outlined_object(dotted(_drawn([(600, monument.OUTLINE_SIDE_Y + 13), (600, 560)]))) is None


def test_a_white_wall_is_no_outline():
    image = _drawn()
    image[150:500, 300:420] = 255
    assert monument.outlined_object(image) is None


def test_no_board_answers_a_reader_after_its_round(monkeypatch):
    class Ui:
        def _mg_dismount(self):
            assert OCR_MG_INTERACT.push_or_press is not None
            raise RuntimeError

    with pytest.raises(RuntimeError):
        monument.MonumentSquare(Ui(), minigame_spec(20385)).run([])
    assert OCR_MG_INTERACT.push_or_press is None


def test_the_goals_of_an_altar_are_longer_on_jp(jp):
    spec = minigame_spec(10199)
    goals = altar.repair_goals(spec)

    def row(text, center):
        x, y = center
        return BoxedResult((x - 20, y - 8, x + 20, y + 8), text, .97)

    rows = [row('巡霊プレートの仕掛けを解いて石柱を修復する1/1', (175, 260)),
            row('守衛モンスターを倒して石柱を修復する0/1', (170, 286)), row('石柱の修復0/1', (81, 313))]
    assert altar.repair_progress(rows, goals) == (1, frozenset({0}))
    x1, _, x2, _ = altar.OCR_ALTAR_ROWS.area
    assert x1 == 15 and 340 <= x2 <= 360
    assert altar._fraction_covered([row('石柱の修復', (81, 313))])
    assert math.dist(altar.OCR_ALTAR_GUARD.area[:2], (291, 280)) < 8


@pytest.mark.parametrize('text', ['開く', '開<', '开<', '開＜'])
def test_the_thin_ku_of_open_is_read_as_a_bracket(jp, text):
    assert in_cn(BoxedResult((787, 353, 829, 375), text, .9)).ocr_text == '开启'


def test_the_slash_of_a_goal_is_read_as_a_letter():
    for text in ('0ノ1', '071', '0/1'):
        assert altar.COUNTER.fullmatch(text).groups() == ('0', '1')
    assert altar.COUNTER.search('修復01') is None


@pytest.mark.parametrize('lang, others, up, back', [
    ('jp', (), False, True), ('jp', (), None, True), ('jp', (), True, True), ('jp', ((3., 0., 0.),), False, False),
    ('cn', (), False, False)])
def test_a_pillar_that_was_pressed_instead_of_a_tablet_is_put_back(lang, others, up, back):
    pillar = 0., 3., 0.
    toggled = []
    board = SimpleNamespace(
        ui=SimpleNamespace(minimap=SimpleNamespace(position=(0., 0.)), is_in_main=lambda: True,
                           camera_set=lambda *_a, **_k: True),
        _active=lambda: True, _twins=lambda point: [], _colour=lambda ahead: up,
        spec=SimpleNamespace(id=10215), pillars=(pillar, *others), raised={pillar},
        _toggle=lambda point: toggled.append((point, point in board.raised)) or True)
    before = game_lang()
    set_game_lang(lang)
    try:
        assert monument.MonumentSquare._other_row(board, {}) is back
    finally:
        set_game_lang(before)
    # It is down now, and is raised again from there. Still up: the game did not take the tap, the push is made again
    assert toggled == ([(pillar, False)] if back and not up else [])


def test_the_colour_of_a_pillar_takes_two_equal_looks(monkeypatch):
    shown = []
    board = monument.MonumentSquare(SimpleNamespace(
        loop=lambda **kw: range(6), is_in_main=lambda: True, device=SimpleNamespace(image=None)),
        minigame_spec(20385))
    board._active = lambda: True
    monkeypatch.setattr(monument, 'pillar_up', lambda image, **kw: shown.pop(0) if shown else None)
    # 10215 JP 12-31 23:22: a skill over the light for one picture
    for looks, state in (([True, True], True), ([False, True, None, True, True], True), ([True, False, True], None),
                         ([None] * 6, None)):
        shown[:] = looks
        assert board._colour() is state


def test_no_row_read_is_not_one_row(monkeypatch):
    from tasks.explore.minigames import runner

    press = BoxedResult((787, 353, 829, 375), '按压', .9)
    board = monument.MonumentSquare(SimpleNamespace(
        loop=lambda **kw: range(3), device=SimpleNamespace(image=None)), minigame_spec(20385))
    for rows, two in (([], None), ([press], False), ([press, press], True)):
        monkeypatch.setattr(type(runner.OCR_MG_INTERACT), 'detect_and_ocr', lambda _ocr, _image, rows=rows: rows)
        assert board._two_rows() is two


@pytest.mark.parametrize('guessed, tapped', [((False, False), True), ((True, False, False), True),
                                             ((True,) * 6, False)])
def test_a_row_told_by_the_distance_alone_is_not_tapped(monkeypatch, guessed, tapped):
    from tasks.explore.minigames import runner

    clicks, turns, looks = [], [], list(guessed)
    board = monument.MonumentSquare(SimpleNamespace(
        loop=lambda **kw: range(len(guessed)), is_in_main=lambda: True, _mg_settle=lambda seconds: None,
        joystick=SimpleNamespace(camera_turn=turns.append),
        device=SimpleNamespace(image=None, click=clicks.append)), minigame_spec(20385))
    board._active = lambda: True

    def look(image, keywords):
        board.guessed = looks.pop(0)
        return P, 'row'

    monkeypatch.setattr(runner, 'find_safe_interact_row', look)
    assert board._row((P,), click=True) is tapped
    assert clicks == ['row'] * tapped and len(turns) == guessed[0]


def test_a_tablet_that_stood_on_a_pillar_leaves_the_row_of_the_pillar(monkeypatch):
    # 10215 JP 12-31 21:52, step 13 of 16
    from tasks.explore.minigames import runner

    pillar = minigame_spec(20385).object_world_pos(minigame_spec(20385).objects_by_spawner(6021500)[0])
    for word, slid in ((None, True), (T, False)):
        board = monument.MonumentSquare(SimpleNamespace(
            _mg_settle=lambda seconds: None, loop=lambda **kw: range(4), is_in_main=lambda: True,
            device=SimpleNamespace(image=None)), minigame_spec(20385))
        board._active = lambda: True
        board.same_rows = 1

        def look(image, keywords, board=board, word=word):
            board.same_rows = 1
            return word and (word, None)

        monkeypatch.setattr(runner, 'find_safe_interact_row', look)
        assert board._check_slide({'box_pos': pillar, 'to_pos': (3., 0., 0.)}) is slid


@pytest.mark.parametrize('before, after, word, slid', [
    # 10215 JP 12-31 21:41: the row that is left is that of the pillar, whatever it was taken for
    (2, 1, T, True), (2, 2, T, False), (2, 2, None, False), (1, 0, None, True), (1, 1, P, False),
    # CN has words that tell
    (0, 0, T, False), (0, 0, None, True),
])
def test_one_row_less_is_that_of_the_tablet_that_slid(monkeypatch, before, after, word, slid):
    from tasks.explore.minigames import runner

    board = monument.MonumentSquare(SimpleNamespace(
        _mg_settle=lambda seconds: None, loop=lambda **kw: range(4), is_in_main=lambda: True,
        device=SimpleNamespace(image=None)), minigame_spec(20385))
    board._active = lambda: True
    board.same_rows = before

    def look(image, keywords):
        if after:
            board.same_rows = after
        return word and (word, None)

    monkeypatch.setattr(runner, 'find_safe_interact_row', look)
    assert board._check_slide({'box_pos': (0., 0., 0.), 'to_pos': (3., 0., 0.)}) is slid


def test_a_pillar_that_is_down_with_the_one_behind_her_still_up():
    # 10202 JP 12-31 22:01: she stood between both, the camera over the second one
    image = np.full((720, 1280, 3), 60, np.uint8)
    image[455:535, 440:760] = 60, 130, 250
    image[545:690, 420:920] = 250, 130, 70
    assert monument.pillar_up(image) is True and monument.pillar_up(image, ahead=True) is False
