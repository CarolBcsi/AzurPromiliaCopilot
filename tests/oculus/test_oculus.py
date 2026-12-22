from alasio.testing.screenshot import image

from assets.oculus.asset import OCULUS_ALL_DONE, OCULUS_CHECK, OCULUS_CLOSE, OCULUS_SUBMIT
from tasks.base.page import page_oculus
from tasks.map.keywords import WorldInteraction_10031
from tasks.oculus.oculus import Oculus, dump_handled, oculus_due, oculus_needed, parse_handled


class TestPanel:
    @image('oculus/panel.webp')
    def test_panel(self, main: Oculus):
        # 弗利斯城邦: 46 held, nothing submitted yet (live 12-16)
        assert main.ui_get_current_page() == page_oculus
        assert main.appear(OCULUS_CHECK)
        assert main.appear(OCULUS_SUBMIT)
        assert main.appear(OCULUS_CLOSE)
        assert not main.appear(OCULUS_ALL_DONE)

    @image('oculus/panel_done.webp')
    def test_panel_done(self, main: Oculus):
        # The same region after 全部提交 (live 12-17): seven levels ticked, 14 held over, nothing left to submit
        assert main.ui_get_current_page() == page_oculus
        assert not main.appear(OCULUS_SUBMIT)
        assert main.appear(OCULUS_ALL_DONE)

    @image('oculus/node_row.webp')
    def test_node_row(self, main: Oculus):
        # In range of 迷迹森林·星脉节点 the HUD lists 织补星律
        assert main.is_in_main()
        assert not main.appear(OCULUS_CHECK)
        assert main.interact_row(WorldInteraction_10031) is not None


    def test_missed_button_is_not_a_visit(self):
        # The panel is open but the button is not recognized: nothing was handed in, the count is not stored
        ui = Oculus.__new__(Oculus)
        ui.loop = lambda **kwargs: range(6)
        ui.handle_reward = lambda: False
        shown = {OCULUS_CHECK}
        ui.appear = lambda button, **kwargs: button in shown

        def tap(button, **kwargs):
            if button not in shown:
                return False
            shown.discard(button)
            return True

        ui.appear_then_click = tap
        assert ui.oculus_submit() is None
        # Tapped, levels left; the region done before
        shown.add(OCULUS_SUBMIT)
        assert ui.oculus_submit() is False
        shown.add(OCULUS_ALL_DONE)
        assert ui.oculus_submit() is True


class TestDecision:
    def test_needed(self):
        assert oculus_needed(100000) == 56
        assert oculus_needed(101000) == 32

    def test_due(self):
        # Never visited
        assert oculus_due(101000, 46, {})
        assert oculus_due(101000, None, {})
        # Nothing new since the last visit
        assert not oculus_due(101000, 20, {101000: 20})
        assert oculus_due(101000, 21, {101000: 20})
        # Every level paid: never again
        assert not oculus_due(101000, 46, {101000: 40})
        # Visited without a panel read, no new reading since
        assert not oculus_due(100000, None, {100000: 0})

    def test_record(self):
        assert parse_handled('100000:59;101000:46;x') == {100000: 59, 101000: 46}
        assert dump_handled({101000: 46, 100000: 59}) == '100000:59;101000:46'
