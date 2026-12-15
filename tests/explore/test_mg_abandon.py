"""End a failed challenge through its own HUD: 重新挑战 -> the exact 放弃挑战 dialog -> no HUD."""
from types import SimpleNamespace

import pytest

from module.base.button import ClickButton
from tasks.explore.minigames import runner, tiles

LINK = ClickButton((27, 320, 117, 342), name='MG_RESTART_LINK')


class Ui:
    def __init__(self, monkeypatch, dialog_ok=True, hud_stays=False):
        self.state = 'hud'
        self.clicks = []
        self.hud_stays = hud_stays
        self.device = SimpleNamespace(image=object(), click=self.click)
        monkeypatch.setattr(tiles, '_tile_reset_dialog', lambda image: dialog_ok)

    mg_abandon_challenge = runner.WorldMinigames.mg_abandon_challenge

    def loop(self, skip_first=False, timeout=None):
        return range(12)

    def is_in_main(self):
        return self.state != 'dialog'

    def _mg_restart_link(self):
        return LINK if self.state == 'hud' else None

    def click_interval(self, button, interval=5):
        self.device.click(button)
        return True

    def click(self, button):
        self.clicks.append(getattr(button, 'name', str(button)))
        if button is LINK:
            self.state = 'dialog'
        elif self.state == 'dialog':
            self.state = 'hud' if self.hud_stays else 'clear'

    def appear(self, button, **kw):
        return self.state == 'dialog' and getattr(button, 'name', '') != 'POPUP_CONFIRM'


def test_failed_rescue_is_given_up_through_the_exact_dialog(monkeypatch):
    ui = Ui(monkeypatch)
    assert ui.mg_abandon_challenge()
    assert ui.clicks == ['MG_RESTART_LINK', 'MG_BOWLING_LEAVE']


@pytest.mark.parametrize('dialog_ok, hud_stays', [(False, False), (True, True)])
def test_unknown_dialog_or_a_hud_that_stays_is_not_reported_as_ended(monkeypatch, dialog_ok, hud_stays):
    ui = Ui(monkeypatch, dialog_ok=dialog_ok, hud_stays=hud_stays)
    assert not ui.mg_abandon_challenge()
    if not dialog_ok:
        # The unknown dialog our tap opened is cancelled, never confirmed.
        assert 'MG_BOWLING_LEAVE' not in ui.clicks and ui.clicks[-1] == 'POPUP_CANCEL'


def test_no_hud_no_action(monkeypatch):
    ui = Ui(monkeypatch)
    ui.state = 'clear'
    assert ui.mg_abandon_challenge()
    assert ui.clicks == []
