from alasio.testing.screenshot import image

from tasks.base.page import page_crisis
from tasks.crisis.crisis import Crisis
from tasks.crisis.keywords import CrisisStage


class TestCrisis:
    @image('crisis/catalog_tier3.webp')
    def test_tier3(self, main: Crisis):
        assert main.ui_page_appear(page_crisis)
        assert main.crisis_tier_selected() == 'III'
        assert 'II' in main.crisis_tiers()
        main.crisis_stage = CrisisStage.find('CrisisStage_10302')
        assert main.crisis_stage_set(main.crisis_stage)
        assert main.ticket_get() == 10

    @image('crisis/catalog.webp')
    def test_tier2(self, main: Crisis):
        assert main.crisis_tier_selected() == 'II'
        main.crisis_stage = CrisisStage.find('CrisisStage_10201')
        assert main.ticket_get() == 8
