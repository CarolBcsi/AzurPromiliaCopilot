import numpy as np

from tasks.kibo.box_inspector import (
    KIBO_GRID_COLS,
    KIBO_GRID_ROWS,
    KIBO_LOCK_BUTTON,
    kibo_inspector_is_locked,
    kibo_parse_name_level,
    kibo_parse_stat_grade,
    kibo_read_inspector,
    kibo_slot_button,
    kibo_slot_center,
    kibo_slot_is_locked,
)
from tasks.kibo.box_rules import BoxReleasePolicy, evaluate_kibo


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
