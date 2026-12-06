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
    def test_handle_adventure_map_exits_overlay_and_secret_modal(self, main: UI, monkeypatch):
        clicks = []
        monkeypatch.setattr(main.device, 'click', lambda btn: clicks.append(btn.name))
        monkeypatch.setattr(popup_mod.OCR_ADVENTURE_MAP, 'ocr_single_line', lambda img: '冒险地图')
        monkeypatch.setattr(popup_mod.OCR_EXPLORE_SECRET, 'ocr_single_line', lambda img: '山谷秘藏')
        main.adventure_map_timer.clear()
        assert main.handle_adventure_map() is True
        assert clicks == ['EXPLORE_SECRET_CLOSE']

        monkeypatch.setattr(popup_mod.OCR_EXPLORE_SECRET, 'ocr_single_line', lambda img: '雾叶密林')
        main.adventure_map_timer.clear()
        assert main.handle_adventure_map() is True
        assert clicks == ['EXPLORE_SECRET_CLOSE', 'ADVENTURE_MAP_EXIT']

        monkeypatch.setattr(popup_mod.OCR_ADVENTURE_MAP, 'ocr_single_line', lambda img: '玩家名片')
        main.adventure_map_timer.clear()
        assert main.handle_adventure_map() is True
        assert clicks == ['EXPLORE_SECRET_CLOSE', 'ADVENTURE_MAP_EXIT', 'MENU_CLOSE']

    @image('base/world_day.webp')
    def test_handle_adventure_map_dismisses_kibo_puzzle_grid(self, main: UI, monkeypatch):
        import numpy as np
        clicks, backs = [], []
        main.device.image = np.full((720, 1280, 3), 50, dtype=np.uint8)
        monkeypatch.setattr(main.device, 'click', lambda btn: clicks.append(btn.name))
        monkeypatch.setattr(main.device, 'key_back', lambda: backs.append(1), raising=False)
        monkeypatch.setattr(popup_mod.OCR_ADVENTURE_MAP, 'ocr_single_line', lambda img: '')
        monkeypatch.setattr(popup_mod.OCR_PUZZLE_GRID, 'ocr_single_line', lambda img: '点击直接释放奇波解谜技能')
        main.adventure_map_timer.clear()
        assert main.handle_adventure_map() is True
        assert clicks == ['PUZZLE_GRID_CLOSE']
        assert backs == [1]

    @image('base/world_day.webp')
    def test_handle_click_blank_dismisses_wild_egg_obtained_splash(self, main: UI, monkeypatch):
        clicks = []
        monkeypatch.setattr(main.device, 'click', lambda btn: clicks.append(btn.name))
        monkeypatch.setattr(popup_mod.OCR_CLICK_BLANK, 'ocr_single_line', lambda img: '')
        monkeypatch.setattr(popup_mod.OCR_EGG_OBTAINED_TITLE, 'ocr_single_line', lambda img: '获得!')
        monkeypatch.setattr(popup_mod.OCR_EGG_OBTAINED_NAME, 'ocr_single_line', lambda img: '稀有的恩赞奇波蛋')
        main.click_blank_timer.clear()
        assert main.handle_click_blank() is True
        assert clicks == ['CLICK_BLANK_CONTINUE']

    @image('base/world_day.webp')
    def test_handle_click_blank_dismisses_minigame_intro_drawer(self, main: UI, monkeypatch):
        clicks = []
        monkeypatch.setattr(main.device, 'click', lambda btn: clicks.append(btn.name))
        monkeypatch.setattr(popup_mod.OCR_CLICK_BLANK, 'ocr_single_line', lambda img: '')
        monkeypatch.setattr(popup_mod.OCR_EGG_OBTAINED_TITLE, 'ocr_single_line', lambda img: '')
        monkeypatch.setattr(popup_mod.OCR_MINIGAME_REWARD, 'ocr_single_line', lambda img: '奖励条件')
        monkeypatch.setattr(popup_mod.OCR_MINIGAME_START, 'ocr_single_line', lambda img: '开始')
        main.click_blank_timer.clear()
        assert main.handle_click_blank() is True
        assert clicks == ['MINIGAME_INTRO_CLOSE']
