"""批量购买, the switch at the foot of every NPC shop: on, every card that is tapped stays selected and is paid for"""
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.shop.world.asset import BATCH_BUY_OFF, BATCH_BUY_ON
from module.base.base import ModuleBase
from module.config.config import Config
from tasks.shop.ui import batch_buy_off
from tests.sim import SimDevice

FRAMES = {'on': 'collection/home/jp_seed_pack.webp', 'off': 'collection/home/seed_shop.webp',
          # the shop fades in, its foot does not show yet
          'fading': 'collection/home/fruit_shop.webp'}


class SwitchSim(SimDevice):
    def __init__(self, clock, states, takes=1):
        self.frames = {state: image_load(file) for state, file in FRAMES.items()}
        self.states = list(states)
        # the tap that turns it off, 0 for none
        self.takes = takes
        self.taps = 0
        super().__init__(clock)

    def render(self):
        return self.frames[self.states.pop(0) if len(self.states) > 1 else self.states[0]]

    def on_click(self, button):
        assert 470 < button.button[0] and button.button[2] < 524 and 655 < button.button[1]
        self.taps += 1
        if self.taps == self.takes:
            self.states = ['off']


class TestBatchBuy:
    @image('home/seed_shop_card.webp')
    @image('home/fruit_shop_sold.webp')
    @image('codex/shop_panel.webp')
    @image('shop/world_town_panel.webp')
    @image('shop/world_books.webp')
    @image('shop/world_traveller_forge_sold.webp')
    def test_off(self, main: ModuleBase):
        # 栗栗花小铺, 特殊兑换 and the shops for 尤尼
        assert main.appear(BATCH_BUY_OFF) and not main.appear(BATCH_BUY_ON)

    @image('home/fruit_shop.webp')
    @image('home/seed_shop_opening.webp')
    def test_not_there(self, main: ModuleBase):
        assert not main.appear(BATCH_BUY_OFF) and not main.appear(BATCH_BUY_ON)

    @pytest.mark.parametrize('states, takes, taps, off', [
        (['off'], 0, 0, True), (['fading', 'fading', 'off'], 0, 0, True),
        (['fading', 'on'], 1, 1, True), (['on'], 2, 2, True),
        # it does not move, or the shop has none: go on without it, the price is checked anyway
        (['on'], 0, 3, False), (['fading'], 0, 0, False)])
    def test_turn_off(self, clock, states, takes, taps, off):
        device = SwitchSim(clock, states, takes)
        start = clock.now
        assert batch_buy_off(ModuleBase(Config('template'), device=device)) is off
        assert device.taps == taps and clock.now - start < 6
