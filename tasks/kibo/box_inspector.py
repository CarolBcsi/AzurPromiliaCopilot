"""
Live-calibrated 1280x720 UI inspector for 奇波小屋 (`page_kibo`), bridging visual OCR/badge
detection straight into `tasks.kibo.box_rules` (`KiboRecord`, `evaluate_kibo`, `plan_box_cleanup`).

Safety invariant:
    - This module NEVER releases any kibo automatically and NEVER unlocks a locked kibo.
    - `box_lock_current()` only transitions unlocked -> locked on precious specimens
      (shiny/starlight/rare, crown, gold gene, 6SSS, or policy-protected).
"""
import re
from datetime import datetime

import cv2
import numpy as np
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Digit, Ocr
from tasks.base.page import page_kibo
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
# The number of the box before its name, 「01 奇波小屋」 (the name can be renamed, the number stays)
OCR_KIBO_BOX_INDEX = Digit((60, 652, 100, 686), name='OCR_KIBO_BOX_INDEX')
# Boxes of 奇波小屋 and slots of a box, game table `game`: PET_BOX_NUM 20, PET_BOX_LIMIT 30
PET_BOX_NUM = 20
PET_BOX_LIMIT = KIBO_GRID_ROWS * KIBO_GRID_COLS
# A full 奇波小屋 has all its boxes looked through for precious kibo once in this many days
FULL_AUDIT_DAYS = 7
KIBO_FILTER_BUTTON = ClickButton((280, 652, 322, 686), name='KIBO_FILTER_BUTTON')
KIBO_SORT_BUTTON = ClickButton((332, 652, 475, 686), name='KIBO_SORT_BUTTON')
KIBO_RELEASE_BUTTON = ClickButton((494, 652, 624, 686), name='KIBO_RELEASE_BUTTON')
KIBO_ORGANIZE_BUTTON = ClickButton((640, 652, 770, 686), name='KIBO_ORGANIZE_BUTTON')

# Release selection mode controls (live-calibrated on 1280x720 page_kibo 放生 mode)
KIBO_RELEASE_QUICK = ClickButton((520, 650, 690, 686), name='KIBO_RELEASE_QUICK')
KIBO_RELEASE_RESET = ClickButton((785, 650, 825, 686), name='KIBO_RELEASE_RESET')
# (the JP client puts 選択済み：N further right, in the button of お別れする)
OCR_KIBO_RELEASE_COUNT = (860, 650, 1160, 685)
KIBO_RELEASE_CONFIRM = ClickButton((850, 646, 1172, 688), name='KIBO_RELEASE_CONFIRM')
KIBO_RELEASE_CANCEL = ClickButton((1190, 650, 1230, 688), name='KIBO_RELEASE_CANCEL')
PROTECTED_STATUS_PILLS = ('特殊', '家园中', '出战中', '编队中', '骑乘中')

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
_RELEASE_COUNT_RE = re.compile(r'(?:已选|選択済み)\s*[:：]?\s*(\d+)')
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


def kibo_slot_has_crown(image: np.ndarray, row: int, col: int, threshold: int = 45) -> bool:
    """
    Detect the golden crown icon centered above grid cell (row, col).
    Uses tightened band `(cy - 64 .. cy - 42)` above the portrait so yellow kibo sprites do not bleed in.
    """
    cx, cy = kibo_slot_center(row, col)
    y1, y2 = max(0, cy - 64), min(image.shape[0], cy - 42)
    x1, x2 = max(0, cx - 18), min(image.shape[1], cx + 18)
    return _gold_pixel_count(image[y1:y2, x1:x2]) >= threshold


def kibo_slot_is_occupied(image: np.ndarray, row: int, col: int, std_threshold: float = 38.0) -> bool:
    """
    Heuristic check for whether grid cell (row, col) contains a kibo portrait vs empty parchment slot.
    Live-calibrated on 60 slots across page_kibo Box 01-02: empty slots std 10.8-26.1; occupied slots std 50.4-69.2.
    """
    cx, cy = kibo_slot_center(row, col)
    y1, y2 = max(0, cy - 26), min(image.shape[0], cy + 26)
    x1, x2 = max(0, cx - 26), min(image.shape[1], cx + 26)
    patch = image[y1:y2, x1:x2]
    if patch is None or patch.size == 0:
        return False
    return float(patch.std()) >= std_threshold


def box_occupied_slots(image: np.ndarray) -> list[tuple[int, int]]:
    """(row, col) of the slots of the box on screen that hold a kibo, row by row."""
    return [
        (r, c)
        for r in range(KIBO_GRID_ROWS)
        for c in range(KIBO_GRID_COLS)
        if kibo_slot_is_occupied(image, r, c)
    ]


def kibo_slot_release_status(image: np.ndarray, row: int, col: int, ocr_fn=None) -> str:
    """
    Read the live status pill directly beneath grid cell (row, col) in `page_kibo` or `放生` mode.
    Live-verified pills: `'特殊'`, `'家园中'`, `'出战中'`. Returns `''` for plain/unprotected slots.
    """
    cx, cy = kibo_slot_center(row, col)
    area = (
        max(0, cx - 44),
        max(0, cy + 42),
        min(image.shape[1], cx + 44),
        min(image.shape[0], cy + 68),
    )
    if ocr_fn is not None:
        lines = list(ocr_fn(area, f'KiboSlotPill_R{row}C{col}'))
    else:
        lines = [r.ocr_text for r in Ocr(area, name=f'KiboSlotPill_R{row}C{col}').detect_and_ocr(image)]
    joined = ''.join(str(t or '').strip() for t in lines)
    for pill in PROTECTED_STATUS_PILLS:
        if pill in joined:
            return pill
    return ''


def kibo_parse_release_count(text: str) -> int | None:
    """Parse `'已选:3'` / `'已选：0'` from `OCR_KIBO_RELEASE_COUNT`."""
    m = _RELEASE_COUNT_RE.search(str(text or '').replace(' ', ''))
    return int(m.group(1)) if m else None


def kibo_read_release_count(image: np.ndarray, ocr_fn=None) -> int | None:
    """Read the selected count in `放生` selection mode from `OCR_KIBO_RELEASE_COUNT`."""
    if ocr_fn is not None:
        lines = list(ocr_fn(OCR_KIBO_RELEASE_COUNT, 'KiboReleaseCount'))
    else:
        lines = [r.ocr_text for r in Ocr(OCR_KIBO_RELEASE_COUNT, name='KiboReleaseCount').detect_and_ocr(image)]
    return kibo_parse_release_count(''.join(str(t or '') for t in lines))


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
    has_crown = False
    is_in_team = False
    is_working = False
    pill = ''
    if row is not None and col is not None:
        if kibo_slot_is_locked(image, row, col):
            is_locked = True
        if kibo_slot_has_crown(image, row, col):
            has_crown = True
        pill = kibo_slot_release_status(image, row, col, ocr_fn=ocr_fn)
        if pill in ('出战中', '编队中', '骑乘中'):
            is_in_team = True
        elif pill == '家园中':
            is_working = True

    is_shiny = any(tok in species_name for tok in _SPECIAL_SHINY_TOKENS)
    is_starlight = any(tok in species_name for tok in _SPECIAL_STARLIGHT_TOKENS)
    is_rare = any(tok in species_name for tok in _SPECIAL_RARE_TOKENS) or (pill == '特殊')

    return KiboRecord(
        species_id=0,
        species_name=species_name,
        is_shiny=is_shiny,
        is_starlight=is_starlight,
        is_rare=is_rare,
        has_crown=has_crown,
        is_locked=is_locked,
        is_in_team=is_in_team,
        is_working=is_working,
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
        """Select grid cell (row, col) and parse its inspector panel into a KiboRecord (no sleep)."""
        self.device.click(kibo_slot_button(row, col))
        settle = Timer(0.4, count=2).start()
        for _ in self.loop(timeout=4):
            if settle.reached():
                break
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
        lock_wait = Timer(2.0, count=3).start()
        for _ in self.loop(timeout=5):
            if kibo_inspector_is_locked(self.device.image):
                logger.info('KiboBox: locked precious kibo')
                return True
            if self.click_interval(KIBO_LOCK_BUTTON, interval=1.2):
                continue
            if lock_wait.reached():
                break
        return kibo_inspector_is_locked(self.device.image)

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

    def box_safe_release(
        self,
        candidates: list[tuple[int, int, KiboRecord]],
        *,
        policy: BoxReleasePolicy | None = None,
        dry_run: bool = True,
    ) -> int:
        """
        Triple-gated safe release workflow inside `page_kibo` 放生 selection mode:
        1. Re-verifies every candidate through `evaluate_kibo` (rejects ANY hard-locked specimen).
        2. Enters 放生 mode and OCRs every candidate's live status pill (`特殊`/`家园中`/`出战中`);
           any protected status pill aborts selection immediately.
        3. Confirms `已选:N` matches exact selected count before confirming; when `dry_run=True`
           (default), exits via `KIBO_RELEASE_CANCEL` without releasing anything.

        Returns:
            int: Number of kibos actually released (always 0 when `dry_run=True`).
        """
        policy = policy or BoxReleasePolicy()
        verified: list[tuple[int, int, KiboRecord]] = []
        for row, col, rec in candidates:
            decision = evaluate_kibo(rec, policy=policy)
            if decision.keep or decision.lock:
                logger.warning(f'KiboBox safe-release rejected protected kibo {rec.species_name}: {decision.reasons}')
                continue
            verified.append((row, col, rec))
        if not verified:
            return 0

        opened_bar = False
        open_wait = Timer(3.0, count=4).start()
        for _ in self.loop(timeout=6):
            if kibo_read_release_count(self.device.image) is not None:
                opened_bar = True
                break
            if self.click_interval(KIBO_RELEASE_BUTTON, interval=1.5):
                continue
            if open_wait.reached():
                break
        if not opened_bar:
            logger.warning('KiboBox: 放生 selection bar did not open, aborting release')
            return 0

        selected: list[tuple[int, int, KiboRecord]] = []
        try:
            for row, col, rec in verified:
                pill = kibo_slot_release_status(self.device.image, row, col)
                if pill:
                    logger.warning(f'KiboBox: aborting slot ({row},{col}) {rec.species_name} — protected pill {pill!r}')
                    continue
                if kibo_slot_is_locked(self.device.image, row, col) or kibo_slot_has_crown(self.device.image, row, col):
                    logger.warning(f'KiboBox: aborting slot ({row},{col}) {rec.species_name} — live lock/crown badge')
                    continue
                target_count = len(selected) + 1
                self.device.click(kibo_slot_button(row, col))
                sel_wait = Timer(1.5, count=2).start()
                for _ in self.loop(timeout=4):
                    if kibo_read_release_count(self.device.image) == target_count or sel_wait.reached():
                        break
                selected.append((row, col, rec))

            count = kibo_read_release_count(self.device.image)
            if not selected or count != len(selected):
                logger.warning(
                    f'KiboBox: release count mismatch (ui={count}, expected={len(selected)}), cancelling safely'
                )
                return 0

            if dry_run:
                logger.info(f'KiboBox: dry-run verified {len(selected)} release candidates, cancelling safely')
                return 0

            clicked_confirm = False
            confirm_wait = Timer(3.0, count=4).start()
            for _ in self.loop(timeout=8):
                if clicked_confirm:
                    if self.handle_popup_confirm():
                        break
                    if kibo_read_release_count(self.device.image) is None:
                        break
                if self.click_interval(KIBO_RELEASE_CONFIRM, interval=1.5):
                    clicked_confirm = True
                    continue
                if confirm_wait.reached():
                    break
            logger.info(f'KiboBox: released {len(selected)} excess kibos after triple safety verification')
            return len(selected)
        finally:
            # Always exit 放生 selection bar cleanly if still open
            close_wait = Timer(3.0, count=4).start()
            for _ in self.loop(timeout=6):
                if kibo_read_release_count(self.device.image) is None:
                    break
                if self.click_interval(KIBO_RELEASE_CANCEL, interval=1.2):
                    continue
                if close_wait.reached():
                    break

    def box_index(self) -> int | None:
        """
        Returns:
            int | None: Number of the box on screen, 1 to PET_BOX_NUM, None if unreadable
        """
        index = OCR_KIBO_BOX_INDEX.ocr_single_line(self.device.image)
        return index if 1 <= index <= PET_BOX_NUM else None

    def box_turn(self, button, index: int | None) -> int | None:
        """
        Turn to the next or previous box.

        Args:
            button: KIBO_BOX_NEXT or KIBO_BOX_PREV
            index: Number of the box on screen

        Returns:
            int | None: Number of the box turned to, None if the arrow did not turn (first / last box)

        Pages:
            in: page_kibo
            out: page_kibo
        """
        self.interval_clear(button)
        for _ in self.loop(timeout=(4, 8)):
            now = self.box_index()
            if now is not None and now != index:
                # Twenty boxes are twenty clicks of one arrow, each one turned a box
                self.device.click_record_remove(button)
                return now
            if self.click_interval(button, interval=1.5):
                continue
        logger.info(f'KiboBox: {button} stays on box {index}')
        return None

    def box_goto_first(self):
        """
        Pages:
            in: page_kibo
            out: page_kibo, box 01 (or the first box the arrows reach)
        """
        self.device.screenshot()
        index = self.box_index()
        for _ in range(PET_BOX_NUM):
            if index == 1:
                return
            turned = self.box_turn(KIBO_BOX_PREV, index)
            if turned is None:
                return
            index = turned

    def box_fill_scan(self) -> dict[int, int]:
        """
        Count the kibo of every box: one look at a box, the arrow to the next one, until the boxes go round to
        the first one again or the arrow stops.

        Returns:
            dict[int, int]: Box number -> kibo in it

        Pages:
            in: page_kibo
            out: page_kibo, the box after the last one counted
        """
        self.box_goto_first()
        self.device.screenshot()
        index = self.box_index() or 1
        fill = {}
        for _ in range(PET_BOX_NUM):
            if index in fill:
                break
            fill[index] = len(box_occupied_slots(self.device.image))
            turned = self.box_turn(KIBO_BOX_NEXT, index)
            if turned is None:
                break
            index = turned
        logger.attr('KiboBoxFill', fill)
        return fill

    def box_full_audit_due(self) -> bool:
        cfg = self.config.KiboBox
        last = str(getattr(cfg, 'FullAudit', '') or '')
        try:
            days = (datetime.now() - datetime.strptime(last, '%Y-%m-%d')).days
        except ValueError:
            return True
        return days >= FULL_AUDIT_DAYS

    @alasio_task('KiboBox')
    def run(self):
        """
        Count the kibo of every box for the dashboard, lock the precious ones; release only by opt-in.

        A full 奇波小屋 stops 星结 and the hatchery, and APC never releases kibo on its own (AutoRelease is off by
        default): the player makes room. Before that, every box is looked through once a week and the precious
        kibo get locked (一键放生 of the game passes locked kibo), otherwise the first BoxPages boxes.
        """
        cfg = getattr(self.config, 'KiboBox', None)
        auto_lock = bool(getattr(cfg, 'AutoLockPrecious', True))
        auto_release = bool(getattr(cfg, 'AutoRelease', False))
        reserve = int(getattr(cfg, 'ReservePerSpecies', 1) or 1)
        box_pages = max(1, int(getattr(cfg, 'BoxPages', 1) or 1))
        policy = BoxReleasePolicy(
            min_purple_genes=1 if getattr(cfg, 'KeepPurpleGenes', True) else 0,
        )

        self.ui_ensure(page_kibo)
        fill = self.box_fill_scan()
        occupied = sum(fill.values())
        capacity = len(fill) * PET_BOX_LIMIT
        self.config.KiboBoxFill.set(occupied, capacity)
        full = capacity > 0 and occupied >= capacity
        if full:
            logger.warning(f'奇波小屋已满 ({occupied}/{capacity})：星结与孵化会停下，APC 不会自动放生，请手动整理')
            if self.box_full_audit_due():
                box_pages = len(fill)
                self.config.KiboBox.FullAudit = datetime.now().strftime('%Y-%m-%d')

        total_kept = 0
        total_candidates = 0
        total_released = 0
        self.box_goto_first()
        self.device.screenshot()
        index = self.box_index()
        for page_idx in range(box_pages):
            image = self.device.image
            slots = box_occupied_slots(image)
            if not slots:
                logger.info(f'KiboBox: box {index} is empty, stopping the audit')
                break
            if not auto_release:
                # A locked kibo is protected already, only release planning needs to read it
                slots = [(r, c) for r, c in slots if not kibo_slot_is_locked(image, r, c)]
            slot_map = {idx: rc for idx, rc in enumerate(slots)}
            to_keep, to_release = self.box_audit_slots(
                slots,
                policy=policy,
                auto_lock_precious=auto_lock,
                reserve_per_species=reserve,
            )
            total_kept += len(to_keep)
            total_candidates += len(to_release)
            logger.info(f'KiboBox box {index}: kept={len(to_keep)}, release_candidates={len(to_release)}')
            if to_release and auto_release:
                cand_tuples = [(*slot_map[rec.slot_index], rec) for rec in to_release if rec.slot_index in slot_map]
                total_released += self.box_safe_release(cand_tuples, policy=policy, dry_run=False)
            if page_idx + 1 < box_pages:
                turned = self.box_turn(KIBO_BOX_NEXT, index)
                if turned is None or turned == 1:
                    break
                index = turned

        logger.attr('KiboBoxAudit', f'kept={total_kept}, candidates={total_candidates}, released={total_released}')
        self.ui_goto_main()
        self.config.task_delay(server_update=True)


KiboBox = KiboBoxInspector
