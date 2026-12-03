from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.map.interact import OCR_INTERACT, WorldInteract
from tasks.map.keywords import Interaction, Interaction_23, Interaction_31, Interaction_34, Interaction_1011
from tests.sim import SimDevice


def center(button):
    x1, y1, x2, y2 = button.button
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestInteraction:
    def test_keywords(self):
        # One keyword per text, from world_interact
        assert Interaction_1011.cn == '特殊兑换' and Interaction_31.cn == '激活星脉节点'
        assert Interaction_23.cn == '开启宝箱' and {23, 24, 25, 29} <= set(Interaction_23.ids)
        assert Interaction_34.cn == '奇波对决·{0}' and Interaction_34.ids == (34, 35, 38)

    def test_find_ocr(self):
        # A name in place of {0}
        assert Interaction.find_ocr('奇波对决·燎焰') is Interaction_34
        assert Interaction.find_ocr('奇波对决燎焰') is Interaction_34
        # An exact text before a name: the duel centre is its own interaction
        assert Interaction.find_ocr('奇波对决中心').cn == '奇波对决中心'
        # The first character not read
        assert Interaction.find_ocr('殊兑换') is Interaction_1011
        assert Interaction.find_ocr('村长') is None
        assert Interaction.find_ocr('') is None

    def test_after_process(self):
        # The HUD shows 宝箱 for the random chests of the field
        assert OCR_INTERACT.after_process('宝箱') == '开启宝箱'
        assert OCR_INTERACT.after_process('特殊兑换') == '特殊兑换'


class TestRows:
    @image('codex/chief_rows.webp')
    def test_shop(self, main: WorldInteract):
        # Next to the 村长: 特殊兑换 and his name (talk), only the first is an interaction text
        assert [r.matched_keyword for r in main.interact_rows()] == [Interaction_1011]
        x, y = center(main.interact_row(Interaction_1011))
        assert 760 <= x <= 900 and 325 <= y <= 355
        assert main.interact_row(Interaction_31) is None

    @image('chest/row.webp')
    def test_chest(self, main: WorldInteract):
        x, y = center(main.interact_row(Interaction_23))
        assert 780 <= x <= 840 and 350 <= y <= 380

    @image('kiboduel/world_duelist.webp')
    def test_duelist(self, main: WorldInteract):
        x, y = center(main.interact_row([Interaction_34, Interaction_1011]))
        assert 780 <= x <= 900 and 350 <= y <= 380

    @image('gather/rows_three.webp')
    def test_gather_rows(self, main: WorldInteract):
        # Plants are named after themselves, no interaction text
        assert main.interact_rows() == []

    @image('base/world_day.webp')
    def test_none(self, main: WorldInteract):
        assert main.interact_row(Interaction_23) is None


class Chest(SimDevice):
    """A field chest: its row until it opens, `taps_needed` taps; the reward popup after it with `popup`"""
    frames = {name: image_load(f'collection/{name}.webp')
              for name in ('chest/row', 'chest/opened', 'base/popup_get_reward', 'base/world_day')}

    def __init__(self, clock, taps_needed=1, popup=False, there=True):
        self.taps_needed = taps_needed
        self.popup = popup
        self.state = 'row' if there else 'none'
        super().__init__(clock)

    def render(self):
        return self.frames[{'row': 'chest/row', 'opened': 'chest/opened', 'reward': 'base/popup_get_reward',
                            'none': 'base/world_day'}[self.state]]

    def on_click(self, button):
        if self.state == 'row':
            self.taps_needed -= 1
            if self.taps_needed <= 0:
                self.state = 'reward' if self.popup else 'opened'
        elif self.state == 'reward':
            self.state = 'opened'


def world(device):
    return WorldInteract(Config('template'), device=device)


class TestUntilGone:
    def test_opened(self, clock):
        device = Chest(clock)
        assert world(device).interact_until_gone(Interaction_23)
        assert len(device.clicks) == 1 and device.state == 'opened'

    def test_reward_popup(self, clock):
        # The reward of the chest goes to ui_additional, then the world HUD without the row
        device = Chest(clock, popup=True)
        assert world(device).interact_until_gone(Interaction_23)
        assert device.state == 'opened'
        assert len(device.clicks) == 2

    def test_tapped_again(self, clock):
        # The first tap was lost: tapped again after `retap`
        device = Chest(clock, taps_needed=2)
        assert world(device).interact_until_gone(Interaction_23)
        assert len(device.clicks) == 2

    def test_stays(self, clock):
        device = Chest(clock, taps_needed=10)
        assert not world(device).interact_until_gone(Interaction_23, taps=3)
        assert len(device.clicks) == 3

    def test_not_there(self, clock):
        device = Chest(clock, there=False)
        start = clock.now
        assert not world(device).interact_until_gone(Interaction_23, wait=3)
        assert device.clicks == []
        assert clock.now - start >= 3
