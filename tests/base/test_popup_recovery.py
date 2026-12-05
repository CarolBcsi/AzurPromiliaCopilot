from alasio.testing.screenshot import image

from tasks.base import popup as popup_mod
from tasks.base.ui import UI


class TestMainPageAndRecovery:
    @image('stroll/scan_glow_ride.webp')
    def test_is_in_main_recognizes_canopy_and_scan_glow(self, main: UI):
        # MAIN_GOTO_MENU luma drops to ~0.79 under active scan glow / purple canopies while MAIN_CHAT stays >0.91
        assert main.is_in_main() is True

    @image('combat/hud_auto_on.webp')
    def test_is_in_main_rejects_dungeon_combat_hud(self, main: UI):
        # Dungeon HUD also shows MAIN_CHAT (~0.999) but has no MAIN_GOTO_MENU (~0.27)
        assert main.is_in_main() is False

    @image('base/world_day.webp')
    def test_handle_click_blank_dismisses_mount_license_overlay(self, main: UI, monkeypatch):
        clicks = []
        monkeypatch.setattr(main.device, 'click', lambda btn: clicks.append(btn))
        monkeypatch.setattr(popup_mod.OCR_CLICK_BLANK, 'ocr_single_line', lambda img: '点击空白处继续')
        main.click_blank_timer.clear()
        assert main.handle_click_blank() is True
        assert len(clicks) == 1
        assert clicks[0].name == 'CLICK_BLANK_CONTINUE'

    @image('base/world_day.webp')
    def test_handle_adventure_map_presses_back(self, main: UI, monkeypatch):
        backs = []
        monkeypatch.setattr(main.device, 'key_back', lambda: backs.append(1), raising=False)
        monkeypatch.setattr(popup_mod.OCR_ADVENTURE_MAP, 'ocr_single_line', lambda img: '冒险地图')
        main.adventure_map_timer.clear()
        assert main.handle_adventure_map() is True
        assert backs == [1]
