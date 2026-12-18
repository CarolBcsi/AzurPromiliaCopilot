from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CONFIRM
from assets.kibo_grow.asset import (
    EVOLVE_CHECK, FACTOR_FRUIT, ITEM_TIP, MUTATION_BUTTON, MUTATION_RESULT, VEIN_BREAK, VEIN_INFUSE, VEIN_LEVEL,
    VEIN_STAGE, VEIN_TAB_ON)
from tasks.kibo_grow.grow import (
    OCR_BOX_INDEX, OCR_BOX_NAME, OCR_MUTATION_CHARGES, OCR_MUTATION_FACTOR, OCR_TIP_COUNT, OCR_TIP_NAME, KiboGrow,
    cjk, leading_number)
from tasks.kibo_grow.plan import dna_by_name, species_by_name


class TestFeed:
    @image('kibo_grow/feed_bat.webp')
    def test_kibo(self, main: KiboGrow):
        species, level, score = main.feed_kibo_parse()
        assert species.cn == '小夜蝠' and level == 80 and score == 6367
        assert not main.appear(VEIN_TAB_ON)

    @image('kibo_grow/feed_bat.webp')
    def test_factors(self, main: KiboGrow):
        assert [d.cn for d in main.factors_read()] == ['伺机而动', '稳重·普通', '敏锐·普通']

    @image('kibo_grow/fruits_factor.webp')
    def test_fruits_factor(self, main: KiboGrow):
        assert main.appear(FACTOR_FRUIT)


class TestVein:
    @image('kibo_grow/vein_infuse.webp')
    def test_infuse(self, main: KiboGrow):
        assert main.appear(VEIN_TAB_ON) and main.appear(VEIN_STAGE)
        assert main.vein_state() == (1, 'infuse', 717)

    @image('kibo_grow/vein_break.webp')
    def test_break(self, main: KiboGrow):
        assert main.vein_state() == (1, 'break', 842)
        assert not main.appear(VEIN_INFUSE)

    @image('kibo_grow/vein_level.webp')
    def test_level(self, main: KiboGrow):
        stage, button, _ = main.vein_state()
        assert (stage, button) == (3, 'level')
        assert not main.appear(VEIN_BREAK)
        assert main.appear(VEIN_LEVEL)

    @image('kibo_grow/tip_uni.webp')
    def test_tip(self, main: KiboGrow):
        image = main.device.image
        assert main.appear(ITEM_TIP)
        assert cjk(OCR_TIP_NAME.ocr_single_line(image)) == '尤尼'
        assert OCR_TIP_COUNT.ocr_single_line(image) == 1209362


class TestEvolve:
    @image('kibo_grow/evolve_dialog.webp')
    def test_dialog(self, main: KiboGrow):
        assert main.appear(EVOLVE_CHECK) and main.appear(POPUP_CONFIRM)


class TestMutation:
    @image('kibo_grow/box_mutation.webp')
    def test_box(self, main: KiboGrow):
        image = main.device.image
        assert leading_number(OCR_BOX_INDEX.ocr_single_line(image)) == 5
        assert species_by_name(cjk(OCR_BOX_NAME.ocr_single_line(image))).cn == '小夜蝠'
        assert main.appear(MUTATION_BUTTON)
        assert OCR_MUTATION_CHARGES.ocr_single_line(image) == 2

    @image('kibo_grow/box_mutation.webp')
    def test_box_select(self, main: KiboGrow):
        # The cell of score 6367 is row 1, column 5; it is selected already so no tap is needed
        assert main.box_select(species_by_name('小夜蝠'), 6367)

    @image('kibo_grow/mutation_result.webp')
    def test_result(self, main: KiboGrow):
        assert main.appear(MUTATION_RESULT)
        assert dna_by_name(cjk(OCR_MUTATION_FACTOR.ocr_single_line(main.device.image))).cn == '好胜·普通'
