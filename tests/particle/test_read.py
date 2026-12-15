from alasio.testing.screenshot import image

from assets.particle.asset import PICKER_CHECK, PICKER_CLOSE
from tasks.base.page import page_home_produce
from tasks.home.panel import OCR_PANEL_STOCK, parse_material
from tasks.particle.farm import ParticleFarm
from tasks.particle.ui import OCR_PICKER_SLOTS, PICKER_ORDER, particle_cap


class TestStove:
    @image('particle/stove_fire.webp')
    def test_fire_card(self, main: ParticleFarm):
        # 元素石炉, 火元素微粒 selected: 拥有数量 6562 (above 6000: the account has 元素星楔)
        assert main.ui_page_appear(page_home_produce)
        assert main.panel_selected('火元素微粒')
        assert not main.panel_selected('冰元素微粒')
        assert OCR_PANEL_STOCK.ocr_single_line(main.device.image) == 6562
        assert not main.appear(PICKER_CHECK)

    @image('particle/stove_ice_not_selected.webp')
    def test_tap_not_taken(self, main: ParticleFarm):
        # The tap on 冰 did not take, the card still shows 火: its 6562 must not be read as 冰 (live 12-15)
        assert main.panel_selected('火元素微粒')
        assert not main.panel_selected('冰元素微粒')
        assert OCR_PANEL_STOCK.ocr_single_line(main.device.image) == 6562

    @image('particle/stove_dark.webp')
    def test_dark_card(self, main: ParticleFarm):
        assert main.panel_selected('暗元素微粒')
        assert OCR_PANEL_STOCK.ocr_single_line(main.device.image) == 3174


class TestPicker:
    @image('particle/picker.webp')
    def test_picker(self, main: ParticleFarm):
        # 选择使用的原料 of the 暗 recipe: 地 水 火 风 冰 雷 ... with owned/needed
        assert main.appear(PICKER_CHECK)
        assert main.appear(PICKER_CLOSE)
        read = [parse_material(ocr.ocr_single_line(main.device.image)) for ocr in OCR_PICKER_SLOTS]
        assert dict(zip(PICKER_ORDER, (owned for owned, _ in read))) == {
            700: 3837, 701: 443, 702: 6562, 703: 5837, 704: 7749}
        assert {need for _, need in read} == {10}


class TestCap:
    def test_cap(self):
        assert particle_cap({}) == 6000
        assert particle_cap({700: 3837, 704: 5999}) == 6000
        # 冰 7749: two 元素星楔 at least
        assert particle_cap({700: 3837, 704: 7749}) == 8000
        assert particle_cap({704: 8000}) == 8000
        # Never below the cap seen before (particles were spent since)
        assert particle_cap({700: 100}, known=9000) == 9000
