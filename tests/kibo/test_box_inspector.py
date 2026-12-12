from alasio.testing.screenshot import image
from tasks.base.ui import UI
from tasks.kibo.box_inspector import kibo_read_release_count
import numpy as np

from tasks.kibo.box_inspector import (
    KIBO_GRID_COLS,
    KIBO_GRID_ROWS,
    KIBO_LOCK_BUTTON,
    KIBO_RELEASE_BUTTON,
    KIBO_RELEASE_CANCEL,
    KIBO_RELEASE_CONFIRM,
    KiboBox,
    KiboBoxInspector,
    kibo_inspector_is_locked,
    kibo_parse_name_level,
    kibo_parse_release_count,
    kibo_parse_stat_grade,
    kibo_read_inspector,
    kibo_slot_button,
    kibo_slot_center,
    kibo_slot_has_crown,
    kibo_slot_is_locked,
    kibo_slot_is_occupied,
    kibo_slot_release_status,
)
from tasks.kibo.box_rules import BoxReleasePolicy, KiboRecord, evaluate_kibo


def test_grid_geometry_6x5():
    assert KIBO_GRID_COLS == 6 and KIBO_GRID_ROWS == 5
    assert kibo_slot_center(0, 0) == (125, 115)
    assert kibo_slot_center(1, 4) == (541, 225)
    btn = kibo_slot_button(2, 0)
    assert btn.area == (93, 303, 157, 367)


def test_parse_stat_grade_and_name_level():
    assert kibo_parse_stat_grade('C7,936') == 'C'
    assert kibo_parse_stat_grade('A441') == 'A'
    assert kibo_parse_stat_grade('A38.5%') == 'A'
    assert kibo_parse_stat_grade('SSS12,340') == 'SSS'
    assert kibo_parse_stat_grade('SS 900') == 'SS'
    assert kibo_parse_stat_grade('1234') == ''
    assert kibo_parse_name_level(['菜鸡', '50/60']) == ('菜鸡', 50)
    assert kibo_parse_name_level(['异色幻蝶 40/60']) == ('异色幻蝶', 40)


def test_lock_pixel_detectors():
    blank = np.full((720, 1280, 3), 175, dtype=np.uint8)
    assert not kibo_inspector_is_locked(blank)
    assert not kibo_slot_is_locked(blank, 1, 4)

    # Paint a golden padlock inside inspector lock ROI and grid cell (1, 4) bottom-right
    locked = blank.copy()
    x1, y1, x2, y2 = KIBO_LOCK_BUTTON.area
    locked[y1 + 5:y1 + 15, x1 + 5:x1 + 15] = (240, 195, 50)
    cx, cy = kibo_slot_center(1, 4)
    locked[cy + 12:cy + 24, cx + 30:cx + 42] = (240, 195, 50)
    assert kibo_inspector_is_locked(locked)
    assert kibo_slot_is_locked(locked, 1, 4)
    assert not kibo_slot_is_locked(locked, 0, 1)


def test_read_inspector_integrates_with_box_rules():
    img = np.full((720, 1280, 3), 175, dtype=np.uint8)
    fake_ocr = {
        'KiboNameLvl': ['菜鸡', '50/60'],
        'KiboStat_hp': ['C7,936'],
        'KiboStat_atk': ['A441'],
        'KiboStat_def': ['C230'],
        'KiboStat_mdef': ['C179'],
        'KiboStat_crit': ['A38.5%'],
        'KiboStat_spd': ['C139'],
        'KiboDna': ['先天', '愉快·优良', '坚毅·普通', '斗士·普通'],
    }
    rec = kibo_read_inspector(
        img,
        slot_index=0,
        row=0,
        col=0,
        ocr_fn=lambda area, name: fake_ocr.get(name, []),
    )
    assert rec.species_name == '菜鸡'
    assert rec.level == 50
    assert rec.stats == {'hp': 'C', 'atk': 'A', 'def': 'C', 'mdef': 'C', 'crit': 'A', 'spd': 'C'}
    assert rec.genes == ['愉快·优良', '坚毅·普通', '斗士·普通']
    assert rec.is_locked is False

    # Shiny species name auto-triggers hard lock in evaluate_kibo
    fake_ocr['KiboNameLvl'] = ['异色幻蝶', '30/60']
    shiny_rec = kibo_read_inspector(
        img,
        slot_index=1,
        ocr_fn=lambda area, name: fake_ocr.get(name, []),
    )
    dec = evaluate_kibo(shiny_rec, policy=BoxReleasePolicy())
    assert dec.keep is True and dec.lock is True


def test_crown_occupied_release_count_and_status_pills():
    assert KiboBox is KiboBoxInspector
    assert kibo_parse_release_count('已选:0') == 0
    assert kibo_parse_release_count('已选：3') == 3
    assert kibo_parse_release_count('普通文本') is None

    # Uniform parchment slot -> empty; colorful kibo portrait -> occupied
    parchment = np.full((720, 1280, 3), 210, dtype=np.uint8)
    assert not kibo_slot_is_occupied(parchment, 0, 0)
    assert not kibo_slot_has_crown(parchment, 1, 2)

    img = parchment.copy()
    cx, cy = kibo_slot_center(1, 2)
    img[cy - 20:cy, cx - 20:cx] = (30, 120, 220)
    img[cy:cy + 20, cx:cx + 20] = (240, 220, 190)
    assert kibo_slot_is_occupied(img, 1, 2)

    # Crown sits in tightened band (cy - 64 .. cy - 42), avoiding yellow sprites lower down at cy - 34
    img[cy - 40:cy - 28, cx - 15:cx + 15] = (245, 200, 40)
    assert not kibo_slot_has_crown(img, 1, 2)
    img[cy - 58:cy - 46, cx - 10:cx + 10] = (245, 200, 40)
    assert kibo_slot_has_crown(img, 1, 2)

    # Live status pills under grid cell map cleanly to protected flags
    assert kibo_slot_release_status(img, 0, 0, ocr_fn=lambda a, n: ['特殊']) == '特殊'
    assert kibo_slot_release_status(img, 0, 1, ocr_fn=lambda a, n: ['家园中']) == '家园中'
    assert kibo_slot_release_status(img, 0, 2, ocr_fn=lambda a, n: ['出战中']) == '出战中'
    assert kibo_slot_release_status(img, 0, 3, ocr_fn=lambda a, n: ['420']) == ''

    def _pill_ocr(_area, name):
        if name.startswith('KiboSlotPill_'):
            return ['特殊']
        if name == 'KiboNameLvl':
            return ['木灵朵', '2/60']
        return []

    rec_special = kibo_read_inspector(
        img,
        slot_index=0,
        row=1,
        col=2,
        ocr_fn=_pill_ocr,
    )
    assert rec_special.has_crown is True
    assert rec_special.is_rare is True
    assert evaluate_kibo(rec_special).keep is True


def test_box_safe_release_triple_safety_gates(clock, monkeypatch):
    from module.config.config import Config
    from tests.sim import SimDevice

    class ReleaseSim(SimDevice):
        def __init__(self):
            self.in_release = False
            self.selected_count = 0
            self.confirmed = False
            self.cancelled = False
            self._img = np.full((720, 1280, 3), 180, dtype=np.uint8)
            super().__init__(clock)

        def render(self):
            return self._img

        def on_click(self, button):
            name = getattr(button, 'name', '')
            if name == KIBO_RELEASE_BUTTON.name:
                self.in_release = True
            elif name == KIBO_RELEASE_CANCEL.name:
                self.in_release = False
                self.selected_count = 0
                self.cancelled = True
            elif name == KIBO_RELEASE_CONFIRM.name:
                self.confirmed = True
                self.in_release = False
            elif name.startswith('KIBO_SLOT_'):
                self.selected_count += 1

    dev = ReleaseSim()
    box = KiboBoxInspector(Config('template'), device=dev)
    box.handle_popup_confirm = lambda: True

    monkeypatch.setattr(
        'tasks.kibo.box_inspector.kibo_read_release_count',
        lambda img, ocr_fn=None: dev.selected_count if dev.in_release else None,
    )
    monkeypatch.setattr(
        'tasks.kibo.box_inspector.kibo_slot_release_status',
        lambda img, r, c, ocr_fn=None: '家园中' if (r, c) == (0, 1) else '',
    )

    plain = KiboRecord(species_id=1, species_name='木灵朵', stats={'hp': 'C'}, genes=['坚毅·普通'], level=2)
    shiny = KiboRecord(species_id=2, species_name='异色木灵朵', is_shiny=True, level=2)

    # Dry-run: shiny rejected by gate 1, (0,1) rejected by gate 2 ('家园中'), (0,2) selected, then cancelled safely
    released = box.box_safe_release([(0, 0, shiny), (0, 1, plain), (0, 2, plain)], dry_run=True)
    assert released == 0
    assert dev.confirmed is False
    assert dev.cancelled is True
    assert dev.in_release is False

    # Opt-in actual release with clean plain candidate -> confirms & returns 1
    dev.cancelled = False
    released2 = box.box_safe_release([(0, 2, plain)], dry_run=False)
    assert released2 == 1
    assert dev.confirmed is True
    assert dev.in_release is False


class TestReleaseModeJP:
    @image('kibo/jp_release_mode.webp')
    def test_selected_count_in_the_release_button(self, main: UI):
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert kibo_read_release_count(main.device.image) == 0
        finally:
            set_game_lang('cn')

    @image('kibo/jp_box.webp')
    def test_no_count_outside_release_mode(self, main: UI):
        assert kibo_read_release_count(main.device.image) is None
