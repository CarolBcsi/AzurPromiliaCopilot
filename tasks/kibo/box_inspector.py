"""
Live-calibrated 1280x720 UI inspector for 奇波小屋 (`page_kibo`), bridging visual OCR/badge
detection straight into `tasks.kibo.box_rules` (`KiboRecord`, `evaluate_kibo`, `plan_box_cleanup`).

Safety invariant:
    - This module NEVER releases any kibo automatically and NEVER unlocks a locked kibo.
    - `box_lock_current()` only transitions unlocked -> locked on precious specimens
      (shiny/starlight/rare, crown, gold gene, 6SSS, or policy-protected).
"""
import re
import time

import cv2
import numpy as np
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.ui import UI
from tasks.kibo.box_rules import (
    BoxReleasePolicy,
    KiboRecord,
    evaluate_kibo,
    parse_kibo_genes,
    plan_box_cleanup,
)

# 6x5 grid (30 slots per box) calibrated on live 1280x720 page_kibo capture
KIBO_GRID_COLS = 6
KIBO_GRID_ROWS = 5
KIBO_GRID_ORIGIN = (125, 115)
KIBO_GRID_STRIDE = (104, 110)
KIBO_GRID_HALF = 32

# Box navigation and bottom controls
KIBO_BOX_PREV = ClickButton((25, 346, 56, 376), name='KIBO_BOX_PREV')
KIBO_BOX_NEXT = ClickButton((710, 346, 740, 376), name='KIBO_BOX_NEXT')
OCR_KIBO_BOX_TITLE = (55, 650, 215, 688)
KIBO_FILTER_BUTTON = ClickButton((280, 652, 322, 686), name='KIBO_FILTER_BUTTON')
KIBO_SORT_BUTTON = ClickButton((332, 652, 475, 686), name='KIBO_SORT_BUTTON')
KIBO_RELEASE_BUTTON = ClickButton((494, 652, 624, 686), name='KIBO_RELEASE_BUTTON')
KIBO_ORGANIZE_BUTTON = ClickButton((640, 652, 770, 686), name='KIBO_ORGANIZE_BUTTON')

# Right-hand inspector panel ROIs (calibrated on live 1280x720 page_kibo capture)
OCR_KIBO_RATING = (825, 72, 945, 102)
OCR_KIBO_NAME_LVL = (830, 100, 1035, 134)
KIBO_CROWN_ICON_AREA = (830, 102, 862, 130)
KIBO_LOCK_BUTTON = ClickButton((1034, 103, 1060, 130), name='KIBO_LOCK_BUTTON')
KIBO_TAB_COMBAT = ClickButton((816, 434, 1020, 470), name='KIBO_TAB_COMBAT')
KIBO_TAB_BASIC = ClickButton((1020, 434, 1226, 470), name='KIBO_TAB_BASIC')
OCR_KIBO_DNA_AREA = (820, 545, 1235, 622)

# Six-stat radar grade ROIs around the hexagonal chart
OCR_KIBO_RADAR_AREAS = {
    'hp': (885, 195, 960, 226),
    'atk': (962, 256, 1025, 286),
    'def': (950, 348, 1015, 378),
    'mdef': (855, 384, 922, 414),
    'crit': (765, 322, 838, 354),
    'spd': (788, 244, 850, 274),
}

_GRADE_RE = re.compile(r'^(SSS|SS|S|A|B|C|D|E|F)\b|^(SSS|SS|S|A|B|C|D|E|F)(?=\d)', re.IGNORECASE)
_LEVEL_RE = re.compile(r'(\d+)\s*/\s*(\d+)')
_SPECIAL_SHINY_TOKENS = ('异色', '闪光')
_SPECIAL_STARLIGHT_TOKENS = ('星彩',)
_SPECIAL_RARE_TOKENS = ('珍迹',)
_DNA_LABEL_NOISE = frozenset({'先天', '后天', '因子', '词条', '天赋'})


def kibo_slot_center(row: int, col: int) -> tuple[int, int]:
    """Center (x, y) of grid cell (row, col) on 1280x720 page_kibo."""
    return (
        KIBO_GRID_ORIGIN[0] + col * KIBO_GRID_STRIDE[0],
        KIBO_GRID_ORIGIN[1] + row * KIBO_GRID_STRIDE[1],
    )


def kibo_slot_button(row: int, col: int) -> ClickButton:
    """Clickable button area for grid cell (row, col)."""
    cx, cy = kibo_slot_center(row, col)
    return ClickButton(
        (cx - KIBO_GRID_HALF, cy - KIBO_GRID_HALF, cx + KIBO_GRID_HALF, cy + KIBO_GRID_HALF),
        name=f'KIBO_SLOT_R{row}C{col}',
    )


def _gold_pixel_count(patch: np.ndarray) -> int:
    if patch is None or patch.size == 0:
        return 0
    hsv = cv2.cvtColor(patch, cv2.COLOR_RGB2HSV)
    mask = (hsv[:, :, 0] >= 12) & (hsv[:, :, 0] <= 32) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 150)
    return int(mask.sum())


def kibo_slot_is_locked(image: np.ndarray, row: int, col: int, threshold: int = 22) -> bool:
    """
    Detect the golden padlock icon at the bottom-right corner of grid cell (row, col).
    Calibrated on live page_kibo: unlocked cells have 0-9 gold px; locked cells have 37-47 gold px.
    """
    cx, cy = kibo_slot_center(row, col)
    y1, y2 = max(0, cy + 8), min(image.shape[0], cy + 34)
    x1, x2 = max(0, cx + 24), min(image.shape[1], cx + 50)
    return _gold_pixel_count(image[y1:y2, x1:x2]) >= threshold


def kibo_inspector_is_locked(image: np.ndarray, threshold: int = 20) -> bool:
    """
    Detect whether the inspector padlock toggle `(1034, 103, 1060, 130)` shows the locked gold state.
    Unlocked padlock is neutral grey (0 gold px, max R-B <= 16).
    """
    x1, y1, x2, y2 = KIBO_LOCK_BUTTON.area
    patch = image[y1:y2, x1:x2]
    return _gold_pixel_count(patch) >= threshold


def kibo_parse_stat_grade(text: str) -> str:
    """Extract canonical aptitude grade ('SSS'..'F') from radar OCR like 'C7,936', 'A38.5%', 'SSS12000'."""
    cleaned = str(text or '').strip().replace(' ', '')
    m = _GRADE_RE.match(cleaned)
    if not m:
        return ''
    return (m.group(1) or m.group(2) or '').upper()


def kibo_parse_name_level(texts: list[str]) -> tuple[str, int]:
    """Parse (species_name, level) from OCR lines in `OCR_KIBO_NAME_LVL` (e.g. ['菜鸡', '50/60'])."""
    name = ''
    level = 1
    for raw in texts:
        s = str(raw or '').strip()
        if not s:
            continue
        m = _LEVEL_RE.search(s)
        if m:
            level = int(m.group(1))
            prefix = s[:m.start()].strip()
            if prefix and not name:
                name = prefix
            continue
        if not name:
            name = s
    return name, level


def kibo_read_inspector(
    image: np.ndarray,
    *,
    slot_index: int = 0,
    row: int | None = None,
    col: int | None = None,
    ocr_fn=None,
) -> KiboRecord:
    """
    Read the currently selected kibo's metadata, six-stat radar grades, DNA genes, and lock status
    from a 1280x720 `page_kibo` screenshot into a `KiboRecord`.
    """
    def _ocr_lines(area, name):
        if ocr_fn is not None:
            return list(ocr_fn(area, name))
        return [r.ocr_text for r in Ocr(area, name=name).detect_and_ocr(image)]

    name_lines = _ocr_lines(OCR_KIBO_NAME_LVL, 'KiboNameLvl')
    species_name, level = kibo_parse_name_level(name_lines)

    stats = {}
    for stat_key, area in OCR_KIBO_RADAR_AREAS.items():
        lines = _ocr_lines(area, f'KiboStat_{stat_key}')
        grade = kibo_parse_stat_grade(lines[0]) if lines else ''
        if grade:
            stats[stat_key] = grade

    raw_dna = _ocr_lines(OCR_KIBO_DNA_AREA, 'KiboDna')
    filtered_dna = [t for t in raw_dna if str(t or '').strip() not in _DNA_LABEL_NOISE]
    parsed_genes = parse_kibo_genes(filtered_dna)
    gene_names = [g.name for g in parsed_genes if g.matched] or filtered_dna

    is_locked = kibo_inspector_is_locked(image)
    if row is not None and col is not None and kibo_slot_is_locked(image, row, col):
        is_locked = True

    is_shiny = any(tok in species_name for tok in _SPECIAL_SHINY_TOKENS)
    is_starlight = any(tok in species_name for tok in _SPECIAL_STARLIGHT_TOKENS)
    is_rare = any(tok in species_name for tok in _SPECIAL_RARE_TOKENS)

    return KiboRecord(
        species_id=0,
        species_name=species_name,
        is_shiny=is_shiny,
        is_starlight=is_starlight,
        is_rare=is_rare,
        has_crown=False,
        is_locked=is_locked,
        is_in_team=False,
        is_working=False,
        stats=stats,
        genes=gene_names,
        level=level,
        slot_index=slot_index,
    )


class KiboBoxInspector(UI):
    """
    Read-only inspection and protective auto-locking mixin for 奇波小屋 (`page_kibo`).
    """

    def box_inspect_slot(self, row: int, col: int, slot_index: int = 0) -> KiboRecord:
        """Select grid cell (row, col) and parse its inspector panel into a KiboRecord."""
        self.device.click(kibo_slot_button(row, col))
        time.sleep(0.35)
        self.device.screenshot()
        return kibo_read_inspector(self.device.image, slot_index=slot_index, row=row, col=col)

    def box_lock_current(self) -> bool:
        """
        Protectively lock the currently inspected kibo if it is unlocked.
        NEVER unlocks an already-locked kibo.

        Returns:
            bool: True if now locked
        """
        if kibo_inspector_is_locked(self.device.image):
            return True
        self.device.click(KIBO_LOCK_BUTTON)
        time.sleep(0.4)
        self.device.screenshot()
        locked = kibo_inspector_is_locked(self.device.image)
        if locked:
            logger.info('KiboBox: locked precious kibo')
        return locked

    def box_audit_slots(
        self,
        slots: list[tuple[int, int]],
        policy: BoxReleasePolicy | None = None,
        auto_lock_precious: bool = True,
        reserve_per_species: int = 1,
    ) -> tuple[list[KiboRecord], list[KiboRecord]]:
        """
        Inspect a list of `(row, col)` cells on the current box page, protectively lock any
        hard-locked precious specimens, and return `(to_keep, to_release)` dry-run plan.
        """
        policy = policy or BoxReleasePolicy()
        records: list[KiboRecord] = []
        for idx, (row, col) in enumerate(slots):
            rec = self.box_inspect_slot(row, col, slot_index=idx)
            if auto_lock_precious and not rec.is_locked:
                decision = evaluate_kibo(rec, policy=policy)
                if decision.lock:
                    logger.info(f'KiboBox: auto-locking {rec.species_name} ({decision.reasons})')
                    if self.box_lock_current():
                        rec = KiboRecord(**{**rec.__dict__, 'is_locked': True})
            records.append(rec)
        return plan_box_cleanup(records, policy=policy, reserve_per_species=reserve_per_species)
