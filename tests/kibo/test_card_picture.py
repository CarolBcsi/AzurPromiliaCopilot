"""The cards of the star-link column by their pictures: 幻彩的星结卡 is never taken for another one."""
import os
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest
from alasio.ext import env
from alasio.testing.screenshot import image

from module.base.imread import imread
from tasks.kibo import catch
from tasks.kibo.card import CARDS
from tasks.kibo.card_picture import CARD_PICTURES, CORNERS_BIG, CORNERS_SMALL, PICTURE, card_kind
from tasks.kibo.catch import CardSlot, KiboCatchUI, card_family
from tasks.kibo.keywords import StarlinkCardKind
from tasks.kibo.special_catch import CARD_ORDER
from tasks.kibo.stock import CardStockRecord
from tests.kibo.test_card_selection import _Column, _Frames

CHROMATIC = StarlinkCardKind.find('幻彩的星结卡')
# CARD_SMALL of the cards of starlink_day.webp from the second one on
SMALL = [(49, 298), (49, 383), (49, 467), (49, 552)]


def show(main, screen):
    """The pictures are kept at half their size: a drawn card fits its marker worse than one of the game"""
    main.device.image = screen
    main.match_multi = lambda button, similarity=.65, **kwargs: KiboCatchUI.match_multi(
        main, button, similarity=similarity, **kwargs)


def kind(name):
    return StarlinkCardKind.find(f'{name}的星结卡')


def draw(screen, card, corner, selected=False):
    """A card of the client on the place of another one"""
    strip = cv2.cvtColor(imread(os.path.join(str(env.PROJECT_ROOT), CARD_PICTURES)), cv2.COLOR_BGR2RGB)
    i = sorted(StarlinkCardKind.instances.values(), key=lambda row: row.rarity_order).index(card)
    width, height = PICTURE
    corners = np.array(CORNERS_BIG if selected else CORNERS_SMALL, np.float32) + np.array(corner, np.float32)
    flat = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    matrix, size = cv2.getPerspectiveTransform(flat, corners), (screen.shape[1], screen.shape[0])
    picture = cv2.warpPerspective(strip[:, i * width:(i + 1) * width], matrix, size)
    mask = cv2.warpPerspective(np.full((height, width), 255, np.uint8), matrix, size) > 127
    out = screen.copy()
    out[mask] = picture[mask]
    return out


@image('kibo/starlink_day.webp')
def test_live_columns(main: KiboCatchUI):
    for file, names in (
            ('day', '奇特 珍贵 出众 闪耀 鎏光'), ('night', '奇特 珍贵 出众 闪耀 鎏光'),
            ('card2', '奇特 珍贵 出众 闪耀 鎏光'), ('bright', '奇特 珍贵 出众 闪耀 鎏光'),
            ('full_beside', '奇特 珍贵 出众 闪耀'), ('banner_in_mode', '奇特 精美 珍贵 出众 闪耀')):
        picture = imread(os.path.join(str(env.PROJECT_ROOT), f'collection/kibo/starlink_{file}.webp'))
        main.device.image = cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)
        assert [slot.kind for slot in main.starlink_cards()] == [kind(name) for name in names.split()], file
        assert not main._card_unread


@image('kibo/starlink_day.webp')
def test_every_card_on_every_place(main: KiboCatchUI):
    for card in StarlinkCardKind.instances.values():
        for corner in SMALL:
            assert card_kind(draw(main.device.image, card, corner), corner, False) is card
        assert card_kind(draw(main.device.image, card, (49, 182), True), (49, 182), True) is card


@image('kibo/starlink_day.webp')
def test_the_chromatic_card_is_blue_by_its_colour(main: KiboCatchUI):
    # No purple, no gold card: the second blue one, the strongest there is
    screen = draw(main.device.image, CHROMATIC, SMALL[1])
    screen[440:, :130] = 90
    x, y = SMALL[1]
    assert card_family(screen, (x - 9, y - 17, x + 35, y + 47)) == 'blue'
    show(main, screen)
    slots = main.starlink_cards()
    assert [slot.family for slot in slots] == ['green', 'blue', 'chromatic']
    assert main.card_choose(slots, card=CARD_ORDER['best']).kind is kind('珍贵')
    assert main.card_choose(slots, card='blue', reserve=slots[1].count) is None


@image('kibo/starlink_day.webp')
def test_one_kind_of_gold_and_the_chromatic_card(main: KiboCatchUI):
    # Whatever the stock record says of a second one
    screen = draw(main.device.image, kind('鎏光'), SMALL[2])
    show(main, draw(screen, CHROMATIC, SMALL[3]))
    slots = main.starlink_cards()
    assert [slot.family for slot in slots[-2:]] == ['gold', 'chromatic']
    # The drawn cards have no number
    slots[-2].count, slots[-1].count = 97, 99
    assert main.card_choose(slots, card=CARD_ORDER['best']) is slots[-2]
    # Both golds: the stronger one first
    show(main, draw(screen, kind('无瑕'), SMALL[3]))
    slots = main.starlink_cards()
    slots[-2].count, slots[-1].count = 97, 3
    assert main.card_choose(slots, card=CARD_ORDER['best']) is slots[-1] and slots[-1].kind is kind('无瑕')


@image('kibo/starlink_day.webp')
def test_a_last_card_without_a_known_picture_is_not_thrown(main: KiboCatchUI):
    # Gold by its colour, but only a grey ring in the middle is that of a card
    x, y = SMALL[3]
    screen = main.device.image.copy()
    ring = screen[y:y + 35, x:x + 27].copy()
    screen[y - 25:y + 54, x - 16:x + 42] = (150, 110, 40)
    screen[y:y + 35, x:x + 27] = ring.mean(axis=2, keepdims=True)
    assert card_family(screen, (x - 9, y - 17, x + 35, y + 47)) == 'gold'
    show(main, screen)
    slots = main.starlink_cards()
    assert len(slots) == 5
    assert slots[-1].kind is None and slots[-1].family == 'chromatic' and main._card_unread
    assert main.card_choose(slots, card='gold') is None


def column(*entries):
    """(card, count, selected) of a column, weakest first"""
    return [CardSlot(i, 'chromatic' if name == '幻彩' else kind(name).colour, count, selected, Slot(i), kind(name))
            for i, (name, count, selected) in enumerate(entries)]


class Slot(int):
    area = (40, 280, 84, 344)


class Column(_Column):
    """The column of the game: five cards from `top` on, a drag moves it"""

    def __init__(self, cards, stock, top=0):
        super().__init__([])
        self.cards, self.top, self.drags = cards, top, []
        self._card_stock = self._stock = CardStockRecord.for_config('column', folder=stock[1])
        self._stock.update_counts({kind(name).item: count for name, count in stock[0].items()}, full=True)
        self._stock.save = Mock()
        self.device = SimpleNamespace(click=self.click)

    def kibo_card_stock(self):
        return self._stock

    def click(self, button):
        self.cards = [(name, count, i - self.top == button) for i, (name, count, _) in enumerate(self.cards)]

    def starlink_cards(self):
        self._card_unread = False
        return column(*self.cards[self.top:self.top + 5])

    def drag(self, down):
        self.drags.append('down' if down else 'up')
        self.top = min(max(self.top + (3 if down else -3), 0), max(len(self.cards) - 5, 0))


class Builder:
    """The finger of a drag"""

    def __init__(self, device, contact=0):
        self.start = self.end = None

    def down(self, x, y):
        self.start = y
        return self

    def move(self, x, y):
        self.end = y
        return self

    def __getattr__(self, name):
        return lambda *args, **kwargs: self


@pytest.fixture
def drags(monkeypatch):
    monkeypatch.setattr(catch, 'Timer', _Frames)

    def use(ui):
        monkeypatch.setattr(Builder, 'send', lambda builder: ui.drag(builder.end < builder.start), raising=False)
        monkeypatch.setattr(catch, 'TouchBuilder', Builder)
        return ui

    return use


def test_the_cheapest_card_is_above_a_column_that_opens_scrolled_down(tmp_path, drags):
    # After a special kibo: it opens at the gold card thrown last
    cards = [('奇特', 25, False), ('珍贵', 12, False), ('出众', 222, False), ('闪耀', 267, False), ('卓然', 53, False),
             ('鎏光', 97, True), ('幻彩', 2, False)]
    known = {name: count for name, count, _ in cards[:-1]}
    ui = drags(Column(cards, (known, str(tmp_path)), top=3))
    assert ui.starlink_card_set(card='cheapest', reserve=5).kind is kind('奇特')
    assert ui.drags == ['up']
    assert ui._stock.count(kind('珍贵')) == 12


def test_a_cheaper_card_that_is_used_up_is_0_in_the_record(tmp_path, drags):
    # Thrown by hand since the last look into the bag. HomeProduce would not make new ones
    cards = [('珍贵', 12, True), ('闪耀', 26, False)]
    ui = drags(Column(cards, ({'普通': 30, '奇特': 8, '珍贵': 12, '闪耀': 26}, str(tmp_path))))
    assert ui.starlink_card_set(card='cheapest', reserve=5).kind is kind('珍贵')
    assert ui.drags == ['up']
    assert [ui._stock.count(card) for card in CARDS[:6]] == [0, 0, 0, 12, 0, 26]
    # Told once
    assert ui.starlink_card_set(card='cheapest', reserve=5).kind is kind('珍贵')
    assert ui.drags == ['up']


def test_an_unread_last_card_is_no_shortage(tmp_path, drags):
    ui = drags(Column([('闪耀', 4, True), ('幻彩', 2, False)], ({'闪耀': 4, '鎏光': 9}, str(tmp_path))))
    read = ui.starlink_cards

    def unread():
        slots = read()
        slots[-1].kind, ui._card_unread = None, True
        return slots

    ui.starlink_cards = unread
    with pytest.raises(catch._CardSelectionUnconfirmed):
        ui.starlink_card_set(card=CARD_ORDER['best'], reserve=5)
    assert ui._stock.count(kind('鎏光')) == 9


def test_one_card_of_a_colour_is_told_by_its_picture(tmp_path):
    record = CardStockRecord.for_config('one_gold', folder=str(tmp_path))
    record.update_slots(column(('珍贵', 12, True), ('无瑕', 3, False), ('幻彩', 2, False)), known_zero_before=True)
    assert record.count(kind('无瑕')) == 3 and record.count(kind('鎏光')) == 0
    assert not record.has(CHROMATIC) or record.count(CHROMATIC) == 0
