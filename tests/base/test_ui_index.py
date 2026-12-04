import numpy as np
from alasio.base.image.imfile import image_load

from module.base.button import ClickButton
from module.config.config import Config
from tasks.base.ui import UI
from tests.sim import SimDevice

PLUS = ClickButton((782, 469, 806, 493), name='PLUS')
MINUS = ClickButton((559, 469, 583, 493), name='MINUS')
FIELD = ClickButton((640, 467, 726, 495), name='FIELD')


def read(image):
    """The counter of Counter, written into the first pixel"""
    return int(image[0, 0, 0])


class Counter(SimDevice):
    """A counter from `low` to `high`, + and - stop there; a missed click when `miss` says so"""

    def __init__(self, clock, value=1, low=1, high=99, readable=True, miss=0):
        self.value, self.low, self.high, self.readable, self.miss = value, low, high, readable, miss
        super().__init__(clock)

    def render(self):
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        image[0, 0] = self.value if self.readable else 0
        return image

    def on_click(self, button):
        if self.miss:
            self.miss -= 1
            return
        if button.name == 'PLUS':
            self.value = min(self.value + 1, self.high)
        elif button.name == 'MINUS':
            self.value = max(self.value - 1, self.low)


def ui(device):
    return UI(Config('template'), device=device)


class TestEnsureIndex:
    def test_up_and_down(self, clock):
        device = Counter(clock)
        main = ui(device)
        assert main.ui_ensure_index(5, letter=read, next_button=PLUS, prev_button=MINUS)
        assert device.value == 5
        # The difference at once, then read again
        assert [str(b) for b in device.clicks] == ['PLUS'] * 4
        assert main.ui_ensure_index(2, letter=read, next_button=PLUS, prev_button=MINUS)
        assert device.value == 2

    def test_already_there(self, clock):
        device = Counter(clock, value=3)
        assert ui(device).ui_ensure_index(3, letter=read, next_button=PLUS, prev_button=MINUS)
        assert device.clicks == []

    def test_missed_clicks(self, clock):
        # The game missed two clicks of the series: one more round
        device = Counter(clock, miss=2)
        assert ui(device).ui_ensure_index(4, letter=read, next_button=PLUS, prev_button=MINUS)
        assert device.value == 4

    def test_beyond_the_limit(self, clock):
        # + stops at what is owned: the nearest value, False
        device = Counter(clock, high=3)
        assert not ui(device).ui_ensure_index(6, letter=read, next_button=PLUS, prev_button=MINUS)
        assert device.value == 3

    def test_unreadable(self, clock):
        device = Counter(clock, readable=False)
        assert not ui(device).ui_ensure_index(4, letter=read, next_button=PLUS, prev_button=MINUS)
        assert device.clicks == []

    def test_slow(self, clock):
        device = Counter(clock)
        assert ui(device).ui_ensure_index(3, letter=read, next_button=PLUS, prev_button=MINUS, fast=False)
        assert device.value == 3


class Field(SimDevice):
    """A number field: a tap opens the input box, what is typed is clamped to `high`"""

    def __init__(self, clock, value=1, high=999, opens=True):
        self.value, self.high, self.opens = value, high, opens
        self.ime = False
        super().__init__(clock)

    def render(self):
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        # The input box covers the field
        image[0, 0] = 0 if self.ime else self.value
        return image

    def on_click(self, button):
        if button.name == 'FIELD' and self.opens:
            self.ime = True

    def is_ime_shown(self):
        return self.ime

    def input_text(self, text, name='INPUT_TEXT', clear=True):
        super().input_text(text, name)
        self.value = min(int(text), self.high)
        self.ime = False


class TestInputNumber:
    def test_type(self, clock):
        device = Field(clock)
        assert ui(device).ui_input_number(120, button=FIELD, letter=read)
        assert device.texts == ['120']
        assert [str(b) for b in device.clicks] == ['FIELD']

    def test_clamped(self, clock):
        # The game takes 50 at most: two tries, then False
        device = Field(clock, high=50)
        assert not ui(device).ui_input_number(80, button=FIELD, letter=read)
        assert device.texts == ['80', '80']
        assert device.value == 50

    def test_no_input_box(self, clock):
        device = Field(clock, opens=False)
        assert not ui(device).ui_input_number(80, button=FIELD, letter=read)
        assert [str(b) for b in device.clicks] == ['FIELD'] * 3
        assert device.texts == []

    def test_already_there(self, clock):
        device = Field(clock, value=7)
        assert ui(device).ui_input_number(7, button=FIELD, letter=read)
        assert device.clicks == [] and device.texts == []


class PotionDialog(SimDevice):
    """
    The use dialog of 凝萃原初水滴 with 2 owned: frames of the game for 1 and 2, then the reward and the bag.
    """
    frames = {name: image_load(f'collection/combat/{name}.webp')
              for name in ('potion_use', 'potion_use_max', 'potion_reward', 'potion_bag_after')}

    def __init__(self, clock):
        self.value = 1
        self.state = 'use'
        super().__init__(clock)

    def render(self):
        if self.state == 'use':
            return self.frames['potion_use' if self.value == 1 else 'potion_use_max']
        return self.frames['potion_' + self.state]

    def on_click(self, button):
        if self.state == 'use':
            if button.name == 'USE_PLUS':
                self.value = min(self.value + 1, 2)
            elif button.name == 'USE_MINUS':
                self.value = max(self.value - 1, 1)
            elif button.name == 'USE_CONFIRM':
                self.state = 'reward'
        elif self.state == 'reward':
            self.state = 'bag_after'


class TestPotionQuantity:
    def potion(self, clock):
        from tasks.combat.potion import StaminaPotion
        device = PotionDialog(clock)
        main = StaminaPotion(Config('template'), device=device)
        # The template config is read only
        main.config.PotionUsedToday.add = lambda n: None
        return main, device

    def test_use_two(self, clock):
        main, device = self.potion(clock)
        assert main.potion_use_confirm(2) == 2
        names = [str(b) for b in device.clicks]
        assert names[:2] == ['USE_PLUS', 'USE_CONFIRM']
        assert device.state == 'bag_after'

    def test_more_than_owned(self, clock):
        # 3 asked, + stops at the 2 owned: the 2 are used, as before ui_ensure_index
        main, device = self.potion(clock)
        assert main.potion_use_confirm(3) == 2
        assert [str(b) for b in device.clicks].count('USE_CONFIRM') == 1


class StuckField(Field):
    """A number field whose input box takes the digits but stays open after ENTER, until BACK"""

    def input_text(self, text, name='INPUT_TEXT', clear=True):
        SimDevice.input_text(self, text, name)
        self.value = min(int(text), self.high)

    def on_key_back(self):
        self.ime = False


class TestInputBoxClosed:
    def test_stays_open(self, clock):
        # ENTER did not close the box (production 2026-12-04 06:34 left one open over the furnace): BACK closes it,
        # the field shows what was typed
        device = StuckField(clock)
        assert ui(device).ui_input_number(42, button=FIELD, letter=read)
        assert device.keys == ['BACK']
        assert device.ime is False

    def test_left_open(self, clock):
        # an input box left open by a stopped run is closed by the popup handler of any page
        from alasio.base.image.imfile import image_load
        import os
        image = image_load(os.path.join(os.path.dirname(__file__), '..', '..', 'collection', 'base',
                                        'ime_number_typed.webp'))

        class Box(SimDevice):
            def render(self):
                return image if not self.keys else np.zeros((720, 1280, 3), dtype=np.uint8)

        device = Box(clock)
        main = ui(device)
        main.device.screenshot()
        assert main.ui_additional()
        assert device.keys == ['BACK']
        main.device.screenshot()
        assert not main.handle_ime()

    def test_not_elsewhere(self, clock):
        # the card of the furnace with its quantity typed, the box closed: nothing to close
        from alasio.base.image.imfile import image_load
        import os
        image = image_load(os.path.join(os.path.dirname(__file__), '..', '..', 'collection', 'home',
                                        'produce_quantity_29.webp'))

        class Card(SimDevice):
            def render(self):
                return image

        main = ui(Card(clock))
        main.device.screenshot()
        assert not main.handle_ime()
