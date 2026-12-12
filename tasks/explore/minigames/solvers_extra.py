"""
Remaining Open-World Exploration Challenge (`探索挑战`) 3-Star Solvers:
- `T14` (`辉印祭坛` & child `type=39` `列序石柱` / `T08` / `T09` / `T13` / guard camp / dark crystal)
- `T07` & `T16` (`祖赞卡之梯` / 图腾叠叠乐, `pageDieDieLe` predictive Lissajous drop-lead solver)
- `T18` (`花灵演奏`, `pageMusicGame` chart-driven single/dual/hold rhythm player)
- `T24` (`深藏器中·乌咪`, 3D world pot whack-a-wumi with green-decoy rejection)
- `T35` (`奇波好伙伴`, `pageKiboLinkGame` `<=2`-bend BFS 连连看 solver on `10×8` & `11×8` boards)
- `T41` (`数绵羊`, `PageCountCloud` rail-camera white `浮云` detector with distractor rejection)

Strictly follows ALAS/SRC state-machine principles: zero `time.sleep`, pure `self.loop()` + `Timer` +
`TouchBuilder.wait(...)`, zero `秘虹晶` spending, and 40 m `field_special_kibo()` zero-attack guard.
"""
from __future__ import annotations

import math
import time as _time
from collections import deque
from typing import Iterable, Optional

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.explore.minigames.data import MinigameObject, MinigameSpec, load_minigames
from tasks.map.world.world import FAILED, SKIP

# Exact 1280x720 UI coordinates extracted from client 3325092 Unity prefabs (2560x1440 Canvas * 0.5)
T16_PLACE_BTN = ClickButton((886, 435, 991, 540), name='T16_PLACE_BTN')
T16_FINISH_EXIT_BTN = ClickButton((436, 508, 605, 548), name='T16_FINISH_EXIT_BTN')
T16_FINISH_RETRY_BTN = ClickButton((680, 508, 849, 548), name='T16_FINISH_RETRY_BTN')

T24_BASIC_ATTACK_BTN = ClickButton((1128, 582, 1184, 638), name='T24_BASIC_ATTACK_BTN')

# Interior of the board frame, excluding the clock and the reset control. Card centres are measured.
T35_BOARD_ROI = (270, 78, 1010, 644)

# PageCountCloud (bid=336972): img_score top-right (1014..1180, 12..88), img_Slider bottom (352..928, 652..720)
T41_PLAYFIELD_ROI = (80, 115, 1200, 635)
OCR_T41_SCORE = Ocr((1060, 18, 1245, 92), name='OCR_T41_SCORE')
# Compact join/result regions for T16 DieDieLe & T18 MusicGame (never run full-screen OCR inside real-time loops)
OCR_T16_JOIN = Ocr((320, 180, 1215, 625), name='OCR_T16_JOIN')
OCR_T16_RESULT = Ocr((380, 120, 900, 565), name='OCR_T16_RESULT')

# Exact 26-step Hamiltonian path on Z_3^3 visiting all 27 (上层=0, 中层=1, 下层=2) states without repeats
_S9 = (2, 2, 1, 2, 2, 1, 2, 2)
T14_PILLAR_HAMILTONIAN: tuple[int, ...] = _S9 + (0,) + _S9 + (0,) + _S9


def parse_t14_child_ids(spec: MinigameSpec) -> list[int]:
    """Return ordered child `PlayableId01..03` IDs for a `T14 辉印祭坛` spec."""
    params = spec.parsed_params()
    out: list[int] = []
    for key in ('PlayableId01', 'PlayableId02', 'PlayableId03'):
        val = params.get(key, '')
        if val.isdigit():
            out.append(int(val))
    return out


def child_playable_spec(parent_spec: MinigameSpec, child_id: int) -> Optional[MinigameSpec]:
    """Load a `type=39` child playable from `minigames.json['child_playables']` as a `MinigameSpec`."""
    raw = load_minigames().get('child_playables', {}).get(str(int(child_id)))
    if not raw:
        return None
    objs = tuple(
        MinigameObject(
            idx=int(o[0]),
            spawner=int(o[1]),
            dx=float(o[2]),
            dz=float(o[3]),
            dy=float(o[4]),
            expand_id=int(o[5]) if len(o) > 5 else 0,
            tag=str(o[6] or '') if len(o) > 6 else '',
        )
        for o in raw.get('objects', ())
    )
    pos = raw['pos']
    return MinigameSpec(
        id=int(raw['id']),
        wm_id=0,
        type=int(raw.get('type', 39) or 39),
        plane=parent_spec.plane,
        region=parent_spec.region,
        pos=(float(pos[0]), float(pos[1]), float(pos[2])),
        scores=(),
        reward='',
        appear='',
        forbid_fly=False,
        forbid_mount=False,
        can_restart=True,
        range=30.0,
        objects=objs,
        str_param=str(raw.get('str_param', '') or ''),
        flt_param=str(raw.get('flt_param', '') or ''),
        int_param=str(raw.get('int_param', '') or ''),
    )


def detect_t16_carrier_x(prev_img: np.ndarray, cur_img: np.ndarray) -> Optional[float]:
    """
    Detect the horizontal pixel X of the oscillating overhead Zuzanka carrier/totem between two
    consecutive 1280x720 frames inside `(x=360..920, y=85..295)`.
    """
    if prev_img is None or cur_img is None or prev_img.shape != cur_img.shape:
        return None
    if cur_img.shape[0] < 310 or cur_img.shape[1] < 930:
        return None
    x1, y1, x2, y2 = 360, 85, 920, 295
    diff = np.abs(cur_img[y1:y2, x1:x2].astype(np.int16) - prev_img[y1:y2, x1:x2].astype(np.int16)).max(axis=2)
    mask = (diff >= 24).astype(np.uint8)
    if int(mask.sum()) < 90:
        return None
    xs = np.where(mask > 0)[1]
    return float(x1 + np.median(xs))


def should_drop_t16_block(
    samples: list[tuple[float, float]],
    x_tower: float = 640.0,
    lead_s: float = 0.22,
    tol_px: float = 20.0,
) -> bool:
    """
    Predict whether pressing `btn_Place` right now will drop the Zuzanka totem within `±tol_px` of
    `x_tower`, accounting for horizontal inertia over `t_fall = 0.169s` + input latency (`lead_s`).
    """
    if len(samples) < 2:
        return False
    (t0, x0), (t1, x1) = samples[-2], samples[-1]
    dt = t1 - t0
    if dt <= 0.02 or dt > 0.9:
        return False
    vx = (x1 - x0) / dt
    if abs(vx) < 25.0 or abs(vx) > 900.0:
        return False
    pred_x = x1 + vx * lead_s
    approaching = (x1 - x_tower) * vx < 0 or abs(x1 - x_tower) <= tol_px * 0.7
    return approaching and abs(pred_x - x_tower) <= tol_px


def resolve_music_chart(music_db: dict, track_name: str, music_name: str = '') -> list[tuple[float, int, float]]:
    """
    Resolve a `T18 花灵演奏` `noteTrackName` to its sorted `[(hit_s, note_type, duration_s), ...]` list.
    Handles `Jenga_BPM102` (empty stub asset) -> `jenga` (`beatgame_06`, 66 notes @ BPM 102) per
    `music_game_config.asset` (`bid=198590`).
    """
    # PL20357 shows blue/blue/blue/pink/pink, with 783/1304/783/1304 ms gaps.
    # The active BeatGame_01 audio event selects the 40-note chart. The raw P3
    # track asset has 75 notes including an extra blue 188 ms after the first.
    if music_name == 'Play_Music_GamePlay_BeatGame_01' and track_name == 'P3_BeatGame_T_115':
        track_name = 'beatgame_01'
    candidates = [track_name]
    if track_name == 'Jenga_BPM102':
        candidates.extend(['jenga', 'beatgame_06'])
    elif track_name:
        candidates.append(track_name.lower())
    for key in candidates:
        entry = music_db.get(key)
        notes = entry.get('notes') if isinstance(entry, dict) else None
        if notes:
            try:
                chart = sorted((float(t), int(kind), float(hold)) for t, kind, hold in notes)
            except (TypeError, ValueError, OverflowError):
                return []
            if all(kind in (1, 2, 3) and math.isfinite(t) and t >= 0 and math.isfinite(hold) and hold >= 0
                   for t, kind, hold in chart):
                return chart
    return []


def group_music_chords(
    notes: Iterable[tuple[float, int, float]],
    chord_tol: float = 0.040,
) -> list[tuple[float, bool, bool, float]]:
    """
    Group raw `(hit_s, note_type, duration_s)` notes into frame-accurate execution events
    `(hit_s, hit_left, hit_right, hold_s)`:
    - `note_type == 1`: Left (Blue)
    - `note_type == 2`: Right (Pink)
    - `note_type == 3` or simultaneous `1 + 2` within `chord_tol`: Dual (Left + Right)
    """
    sorted_notes = sorted(notes, key=lambda x: x[0])
    events: list[tuple[float, bool, bool, float]] = []
    for hit_s, ntype, dur_s in sorted_notes:
        left = ntype in (1, 3)
        right = ntype in (2, 3)
        if events and abs(hit_s - events[-1][0]) <= chord_tol:
            pt, pl, pr, pd = events[-1]
            events[-1] = (pt, pl or left, pr or right, max(pd, float(dur_s)))
        else:
            events.append((float(hit_s), left, right, max(0.0, float(dur_s))))
    return events


def detect_t24_yellow_wumi_blobs(image: np.ndarray) -> list[tuple[int, int, int]]:
    """
    Detect popped-up cream/yellow real Wumi in `T24 深藏器中·乌咪` (`(x, y, area)` sorted by area desc)
    while strictly rejecting green leafy `fake` decoys (`H_cv in [37, 88]`).
    """
    if image is None or getattr(image, 'ndim', 0) < 3 or image.shape[0] < 650:
        return []
    x1, y1, x2, y2 = 220, 150, 1020, 590
    roi = image[y1:y2, x1:x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_RGB2HSV)
    yellow_mask = (
        (hsv[:, :, 0] >= 12)
        & (hsv[:, :, 0] <= 34)
        & (hsv[:, :, 1] >= 58)
        & (hsv[:, :, 2] >= 165)
    ).astype(np.uint8)
    green_mask = (
        (hsv[:, :, 0] >= 37)
        & (hsv[:, :, 0] <= 88)
        & (hsv[:, :, 1] >= 65)
        & (hsv[:, :, 2] >= 95)
    ).astype(np.uint8)
    num, _labels, stats, centroids = cv2.connectedComponentsWithStats(yellow_mask, connectivity=8)
    hits: list[tuple[int, int, int]] = []
    for idx in range(1, num):
        area = int(stats[idx, cv2.CC_STAT_AREA])
        if area < 140 or area > 12000:
            continue
        bx = int(stats[idx, cv2.CC_STAT_LEFT])
        by = int(stats[idx, cv2.CC_STAT_TOP])
        bw = int(stats[idx, cv2.CC_STAT_WIDTH])
        bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
        top_y1 = max(0, by - 28)
        green_above = int(
            green_mask[top_y1:by + bh // 2, max(0, bx - 8):min(roi.shape[1], bx + bw + 8)].sum()
        )
        if green_above > area * 0.65:
            continue
        cx = int(round(x1 + centroids[idx][0]))
        cy = int(round(y1 + centroids[idx][1]))
        hits.append((cx, cy, area))
    hits.sort(key=lambda item: item[2], reverse=True)
    return hits


def solve_lianliankan_pair(grid: list[list[int]]) -> Optional[tuple[tuple[int, int], tuple[int, int]]]:
    """
    Find one valid `<= 2`-bend (`<= 3` orthogonal segments) matching tile pair `((r1, c1), (r2, c2))`
    on an `H × W` integer board (`0` = empty/disabled, `> 0` = species label), allowing outer-border
    routing on `(H + 2) × (W + 2)`.
    """
    h = len(grid)
    w = len(grid[0]) if h else 0
    if h == 0 or w == 0:
        return None
    pad = [[0] * (w + 2) for _ in range(h + 2)]
    by_val: dict[int, list[tuple[int, int]]] = {}
    for r in range(h):
        for c in range(w):
            v = int(grid[r][c])
            pad[r + 1][c + 1] = v
            if v > 0:
                by_val.setdefault(v, []).append((r, c))

    dirs = ((-1, 0), (1, 0), (0, -1), (0, 1))
    for _val, cells in by_val.items():
        if len(cells) < 2:
            continue
        targets = {(r + 1, c + 1): (r, c) for r, c in cells}
        for sr, sc in cells:
            pr, pc = sr + 1, sc + 1
            best_turns = [[[4] * 4 for _ in range(w + 2)] for _ in range(h + 2)]
            q: deque[tuple[int, int, int, int]] = deque()
            for d_idx, (dr, dc) in enumerate(dirs):
                nr, nc = pr + dr, pc + dc
                if 0 <= nr < h + 2 and 0 <= nc < w + 2:
                    best_turns[nr][nc][d_idx] = 0
                    q.append((nr, nc, d_idx, 0))
            while q:
                r, c, d_idx, turns = q.popleft()
                if turns > best_turns[r][c][d_idx]:
                    continue
                if (r, c) in targets and (r, c) != (pr, pc):
                    return (sr, sc), targets[(r, c)]
                if pad[r][c] != 0:
                    continue
                for nd_idx, (dr, dc) in enumerate(dirs):
                    nt = turns + (0 if nd_idx == d_idx else 1)
                    if nt > 2:
                        continue
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < h + 2 and 0 <= nc < w + 2 and nt < best_turns[nr][nc][nd_idx]:
                        best_turns[nr][nc][nd_idx] = nt
                        if nd_idx == d_idx:
                            q.appendleft((nr, nc, nd_idx, nt))
                        else:
                            q.append((nr, nc, nd_idx, nt))
    return None


def solve_lianliankan_board(grid: list[list[int]]) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """Iteratively solve a `T35` 连连看 board, returning the ordered list of `((r1, c1), (r2, c2))` taps."""
    work = [list(row) for row in grid]
    moves: list[tuple[tuple[int, int], tuple[int, int]]] = []
    while True:
        pair = solve_lianliankan_pair(work)
        if pair is None:
            break
        (r1, c1), (r2, c2) = pair
        work[r1][c1] = 0
        work[r2][c2] = 0
        moves.append(pair)
    return moves


def parse_t35_disabled_cells(raw: str) -> set[tuple[int, int]]:
    """Parse `disabledCells#0,0;1,1;...` into `{(row, col), ...}`."""
    out: set[tuple[int, int]] = set()
    for tok in str(raw or '').split(';'):
        parts = tok.strip().split(',')
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            out.add((int(parts[0]), int(parts[1])))
    return out


def cluster_t35_board_icons(
    image: np.ndarray,
    width: int,
    height: int,
    disabled: set[tuple[int, int]],
    roi: tuple[int, int, int, int] = T35_BOARD_ROI,
    n_species: int = 8,
) -> tuple[list[list[int]], dict[tuple[int, int], tuple[int, int]]]:
    """Only return a grid for a verified complete deal. Never invent pairs for odd or unknown images."""
    from tasks.explore.minigames.kibo_link import read_board

    board = read_board(image, width, height, disabled, roi)
    if board is None or max(max(row) for row in board.grid) != n_species:
        return [[0] * width for _ in range(height)], {}
    return board.grid, board.centers


def detect_t41_white_sheep_blobs(image: np.ndarray) -> list[tuple[int, int, int]]:
    """
    Detect pure-white/cream `浮云` wool targets in `PageCountCloud` (`T41 数绵羊`) inside
    `T41_PLAYFIELD_ROI = (80, 115, 1200, 635)` while rejecting brown/grey distractors (`重岩蹄` / `咩嗷仔`).
    """
    if image is None or getattr(image, 'ndim', 0) < 3 or image.shape[0] < 650:
        return []
    x1, y1, x2, y2 = T41_PLAYFIELD_ROI
    roi = image[y1:y2, x1:x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 1] <= 46) & (hsv[:, :, 2] >= 202)).astype(np.uint8)
    kernel = np.ones((3, 3), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    num, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out: list[tuple[int, int, int]] = []
    for idx in range(1, num):
        area = int(stats[idx, cv2.CC_STAT_AREA])
        if area < 180 or area > 8500:
            continue
        bw = int(stats[idx, cv2.CC_STAT_WIDTH])
        bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
        aspect = bw / max(float(bh), 1.0)
        if aspect < 0.40 or aspect > 2.6:
            continue
        cx = int(round(x1 + centroids[idx][0]))
        cy = int(round(y1 + centroids[idx][1]))
        out.append((cx, cy, area))
    out.sort(key=lambda item: item[2], reverse=True)
    return out


class ExtraMinigameSolversMixin:
    """Solvers for `T07`, `T14`, `T16`, `T18`, `T24`, `T35`, and `T41`."""

    def _solve_t14_rotary_pillar(self, child_spec: MinigameSpec) -> bool:
        """
        Solve a `bp=300732` `列序石柱` (`altar_organ_num`) 3-ring rotary pillar using the exact
        26-step Hamiltonian cycle `T14_PILLAR_HAMILTONIAN` over Z_3^3.
        Stops the instant the `上层 / 中层 / 下层` interact rows vanish (puzzle solved!).
        """
        from tasks.explore.minigames.runner import FORBIDDEN_DIALOG_WORDS, OCR_MG_INTERACT

        self._mg_move_to(child_spec.plane, child_spec.pos, threshold=1.6, allow_fly=True, timeout=22.0)
        self._mg_dismount()
        self._mg_settle(1.0)

        ring_names = ('上层', '中层', '下层')

        def _read_rings() -> dict[int, ClickButton]:
            found: dict[int, ClickButton] = {}
            for res in OCR_MG_INTERACT.detect_and_ocr(self.device.image):
                txt = str(res.ocr_text or '').replace(' ', '').strip()
                if any(bad in txt for bad in FORBIDDEN_DIALOG_WORDS):
                    continue
                for idx, rname in enumerate(ring_names):
                    if rname in txt and idx not in found:
                        found[idx] = res.button
            return found

        rings = _read_rings()
        if not rings:
            logger.info(f'T14 rotary pillar child={child_spec.id}: no 上层/中层/下层 rows (already solved)')
            return True

        logger.info(f'T14 rotary pillar child={child_spec.id}: stepping Z_3^3 Hamiltonian sequence')
        for step_i, ring_idx in enumerate(T14_PILLAR_HAMILTONIAN):
            rings = _read_rings()
            if not rings:
                logger.info(f'T14 rotary pillar child={child_spec.id}: solved at step {step_i}!')
                return True
            btn = rings.get(ring_idx) or next(iter(rings.values()))
            self.device.click(btn)
            self._mg_settle(1.15)
            if not self.is_in_main():
                self.close_overlay_to_main(timeout=6.0, settle=0.6)
                return True
        return not _read_rings()

    def solve_t14_altar(self, spec: MinigameSpec) -> str:
        """
        Type 14 (`辉印祭坛`, 7 instances on `100000`, 3★ = complete 3 sub-organs + claim 3 chests):
        Resolves each `PlayableId01..03` child challenge (`T08` tiles, `T09` pillars, `T13` monument
        chess, `99010` guard waves, `6021530` dark crystals, `6040900` spirit pad, `300732` rotary
        pillar), then returns to `spec.pos` to claim all 3 spawned altar chests!
        """
        from tasks.map.route.planner import RouteStop

        for cid in parse_t14_child_ids(spec):
            cspec = child_playable_spec(spec, cid)
            if cspec is None:
                continue
            spawners = {o.spawner for o in cspec.objects}
            logger.info(f'T14 pl={spec.id}: solving sub-challenge child={cid} spawners={sorted(spawners)}')
            if 6040720 in spawners:
                self.solve_t08_one_stroke_tiles(cspec)
            elif 6021523 in spawners:
                self.solve_t09_spirit_steps(cspec)
            elif 6021490 in spawners:
                self.solve_t13_monument_square(cspec)
            elif 99010 in spawners:
                self._mg_move_to(cspec.plane, cspec.pos, threshold=2.5, allow_fly=True, timeout=22.0)
                self._mg_dismount()
                if self.field_special_kibo() is not None:
                    return SKIP
                self.field_fight(timeout=90, provoke=True, shiny_action='abort')
            elif 6021530 in spawners:
                for node in cspec.objects_by_spawner(6021530):
                    wp = cspec.object_world_pos(node)
                    self._mg_move_to(cspec.plane, wp, threshold=2.0, allow_fly=True, timeout=18.0)
                    self._mg_dismount()
                    if self.field_special_kibo() is not None:
                        return SKIP
                    for _ in range(6):
                        self.device.click(T24_BASIC_ATTACK_BTN)
                        self._mg_settle(0.45)
            elif 6040900 in spawners:
                for pad in cspec.objects_by_spawner(6040900):
                    wp = cspec.object_world_pos(pad)
                    self._mg_move_to(cspec.plane, wp, threshold=1.5, allow_fly=True, timeout=18.0)
                    self._mg_dismount()
                    self.collect_puzzle(RouteStop(position=(wp[0], wp[1]), kind='puzzle'))
            else:
                self._solve_t14_rotary_pillar(cspec)

        self._mg_move_to(spec.plane, spec.pos, threshold=2.2, allow_fly=True, timeout=22.0)
        self._mg_dismount()
        return self._mg_claim_all_rewards(spec, require_chest=True)

    def solve_t16_zuzanka_stack(self, spec: MinigameSpec) -> str:
        """
        Type 7 & Type 16 (`祖赞卡之梯` / 图腾叠叠乐, 9 instances total, `pageDieDieLe` `bid=337878`):
        Approaches the exact `base` (`6040970`/`6044001`) coordinate, verifies zero `秘虹晶` on
        `pageDieDieLeJoin` (when `IsActiveJenga` is not pre-active), and drops totems at `(938, 487)`
        using predictive Lissajous center-crossing lead until `target_3star_score`!
        """
        from tasks.explore.minigames.runner import FORBIDDEN_DIALOG_WORDS

        bases = spec.objects_by_tag('base') or spec.objects_by_spawner(6044001, 6040970, 6044000)
        base_pos = spec.object_world_pos(bases[0]) if bases else spec.pos
        offset_pos = (base_pos[0] + 1.8, base_pos[1], base_pos[2])
        self._mg_move_to(spec.plane, offset_pos, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=22.0)
        self._mg_dismount()
        trig = self._mg_trigger_prompt(
            spec,
            keywords=('祖赞卡', '图腾', '搭建', '修复', '挑战', '开启', '开始', '互动', '调查', '对话'),
            wait_s=3.8,
        )
        if not trig or trig == 'overlay':
            return FAILED
        self._mg_settle(1.4)

        params = spec.parsed_params()
        is_active_jenga = params.get('IsActiveJenga') == '1'
        rows = OCR_T16_JOIN.detect_and_ocr(self.device.image)
        joined = ' '.join(r.ocr_text for r in rows)
        if any(bad in joined for bad in FORBIDDEN_DIALOG_WORDS):
            logger.warning(f'T{spec.type:02d} pl={spec.id}: forbidden keyword in join page {joined[:80]!r}, aborting')
            self._mg_safe_exit()
            return SKIP
        if '不足' in joined:
            logger.info(f'T{spec.type:02d} pl={spec.id}: insufficient Yuni/totems ({joined[:60]!r}), skipping')
            self._mg_safe_exit()
            return SKIP
        if self.appear(POPUP_CONFIRM):
            return FAILED
        if not is_active_jenga:
            if self.is_in_main() or '祖赞卡' not in joined:
                return FAILED
            clicked_join = False
            for r in rows:
                t = str(r.ocr_text or '').replace(' ', '')
                if t in ('搭建祖赞卡之梯', '搭建', '开始挑战', '开始'):
                    self.device.click(r.button)
                    clicked_join = True
                    break
            if not clicked_join:
                return FAILED
            self._mg_settle(1.8)
        self._mg_dismiss_intro()

        target_max = int(params.get('TargetMaxCount', 20) or 20)
        max_drops = max(target_max + 4, (spec.target_3star_score or 12) + 4)
        is_cloud = getattr(getattr(self.config, 'Alas', None), 'Game', None) is not None and (
            getattr(self.config.Alas.Game, 'Platform', '') == 'cloud_web'
        )
        lead_s = 0.23 if is_cloud else 0.19

        for retry in range(3):
            drops = 0
            samples: list[tuple[float, float]] = []
            prev_img = None
            drop_cd = Timer(0.85).start()
            game_deadline = Timer(75.0, count=20).start()

            for _ in self.loop(timeout=80.0):
                if self.is_in_main() or game_deadline.reached() or drops >= max_drops:
                    break
                if hasattr(self, 'appear') and self.appear(GET_REWARD):
                    break
                cur_img = self.device.image
                now = _time.monotonic()
                cx = detect_t16_carrier_x(prev_img, cur_img) if prev_img is not None else None
                prev_img = cur_img.copy()
                if cx is not None:
                    samples.append((now, cx))
                    if len(samples) > 5:
                        samples = samples[-5:]
                if self.appear(POPUP_CONFIRM):
                    return FAILED
                if drop_cd.reached() and should_drop_t16_block(samples, x_tower=640.0, lead_s=lead_s, tol_px=22.0):
                    self.device.click(T16_PLACE_BTN)
                    drops += 1
                    samples.clear()
                    drop_cd.reset()

            if self.is_in_main():
                break
            f_rows = OCR_T16_RESULT.detect_and_ocr(self.device.image)
            f_txt = ' '.join(r.ocr_text for r in f_rows)
            if self.appear(POPUP_CONFIRM) or any(bad in f_txt for bad in FORBIDDEN_DIALOG_WORDS):
                return FAILED
            if ('挑战失败' in f_txt or '未达成' in f_txt) and retry < 2:
                logger.info(f'T{spec.type:02d} pl={spec.id}: retry #{retry + 1} via T16_FINISH_RETRY_BTN')
                self.device.click(T16_FINISH_RETRY_BTN)
                self._mg_settle(1.8)
                continue
            if not any(t in f_txt for t in ('挑战失败', '未达成', '挑战成功', '挑战完成')):
                return FAILED
            self.device.click(T16_FINISH_EXIT_BTN)
            self._mg_settle(1.5)
            break

        self._mg_safe_exit()
        return self._mg_claim_all_rewards(spec, require_chest=True)

    def _t18_sync(self, notes):
        from assets.base.popup.asset import GUIDE_CARD_CHECK
        from tasks.explore.minigames.flower_music import controls_visible, note_heads, sync_origin

        controls_at = None
        start = _time.monotonic()
        for _ in self.loop(skip_first=False, timeout=24.0):
            end = _time.monotonic()
            captured = (start + end) / 2
            frame_time = end - start
            start = end
            if self.appear(GUIDE_CARD_CHECK):
                self.handle_guide_card()
                controls_at = None
                continue
            if self.is_in_main() or not controls_visible(self):
                continue
            if controls_at is None:
                controls_at = captured
                continue
            match = sync_origin(controls_at, captured, note_heads(self.device.image), notes)
            if match:
                origin, index = match
                logger.info(f'T18: acquired chart note {index + 1}, frame interval {frame_time:.3f}s')
                return origin, frame_time
        return None

    def _t18_result(self, spec):
        from assets.explore.asset import MG_MUSIC_RESULT_CHECK, MG_MUSIC_RESULT_END
        from tasks.explore.minigames.flower_music import OCR_MUSIC_COMPLETION, completion_percent

        previous = None
        exited = False
        for _ in self.loop(skip_first=False, timeout=18.0):
            if self.is_in_main():
                return self._mg_claim_all_rewards(spec, require_chest=True)
            if self.appear(POPUP_CONFIRM):
                return FAILED
            if self.appear_then_click(GET_REWARD):
                continue
            if exited:
                continue
            if self.appear(MG_MUSIC_RESULT_CHECK) and self.appear(MG_MUSIC_RESULT_END):
                value = completion_percent(OCR_MUSIC_COMPLETION.ocr_single_line(self.device.image))
                if value is not None and value == previous:
                    # PL20357: the result is a percentage, not a count of the
                    # highest-tier chests. The reward collector verifies gold.
                    logger.info(f'T18 pl={spec.id}: completion {value:.2f}%')
                    self.device.click(MG_MUSIC_RESULT_END)
                    exited = True
                previous = value
            else:
                previous = None
        return FAILED

    def solve_t18_flower_music(self, spec: MinigameSpec) -> str:
        """Touch the petal, wait through the cutscene/guide and synchronise with the moving staff."""
        from tasks.explore.minigames.flower_music import (
            adjust_origin, controls_visible, input_lead, note_heads, play_due,
        )

        params = spec.parsed_params()
        track = params.get('noteTrackName', '')
        notes = resolve_music_chart(load_minigames().get('music', {}), track, params.get('musicName', ''))
        chords = group_music_chords(notes)
        starts = spec.objects_by_tag('base') or spec.objects_by_spawner(6021180)
        if not chords or len(starts) != 1:
            return SKIP
        start_pos = spec.object_world_pos(starts[0])
        if not self._mg_move_to(spec.plane, start_pos, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=22.0):
            return FAILED
        self._mg_dismount()
        # PL20357 shows 触摸花瓣. A missing prompt or a non-world overlay is not a start.
        if self._mg_trigger_prompt(spec, keywords=('触摸花瓣',), wait_s=3.8) != '触摸花瓣':
            return FAILED

        self.device.screenshot_interval_set(0.1)
        try:
            match = self._t18_sync(notes)
            if match is None:
                logger.warning(f'T18 pl={spec.id}: could not synchronise with {track}')
                return FAILED
            origin, frame_time = match
            lead = input_lead(frame_time)
            logger.info(f'T18 pl={spec.id}: {len(chords)} notes, synced at {_time.monotonic() - origin:.3f}s '
                        f'with {lead:.3f}s input lead')
            index = 0
            start = _time.monotonic()
            lost = 0
            for _ in self.loop(timeout=chords[-1][0] + chords[-1][3] + 1):
                now = _time.monotonic()
                if self.is_in_main() or self.appear(POPUP_CONFIRM):
                    return FAILED
                if not controls_visible(self):
                    # A pressed key can briefly be animated. Do not send further input
                    # until both controls have been independently reacquired.
                    lost += 1
                    if lost >= 4:
                        logger.warning(f'T18 pl={spec.id}: lost controls at note {index}/{len(chords)}')
                        return FAILED
                    start = now
                    continue
                lost = 0
                if 0.05 <= now - start <= 1.4:
                    frame_time = 0.7 * frame_time + 0.3 * (now - start)
                    origin = adjust_origin(origin, (start + now) / 2, note_heads(self.device.image), notes)
                index = play_due(self.device, chords, index, _time.monotonic() - origin + lead, frame_time)
                if index == len(chords):
                    break
                start = _time.monotonic()
            else:
                return FAILED
        finally:
            self.device.screenshot_interval_set()

        return self._t18_result(spec)

    def solve_t24_pot_whack_wumi(self, spec: MinigameSpec) -> str:
        """
        Type 24 (`深藏器中·乌咪`, 7 instances, 3D world pot whack-a-wumi):
        Reads `entry` (`6040761`), enforces 40 m shiny zero-attack guard, stands at the pot cluster
        centroid, and whacks real yellow/cream Wumi while skipping green leafy decoys until `tier3`!
        """
        from tasks.explore.minigames.runner import OCR_MG_TOP_LEFT_GOAL, parse_progress_pair

        entries = spec.objects_by_tag('entry') or spec.objects_by_spawner(6040761)
        holes = spec.objects_by_tag('hole') or spec.objects_by_spawner(6040770)
        start_pos = spec.object_world_pos(entries[0]) if entries else spec.pos
        self._mg_move_to(spec.plane, start_pos, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=22.0)
        self._mg_dismount()
        if self.field_special_kibo() is not None:
            logger.warning(f'T24 pl={spec.id}: special/shiny kibo within 40m, skipping with zero attacks')
            return SKIP

        trig = self._mg_trigger_prompt(
            spec,
            keywords=('阅读', '调查', '查看', '挑战', '开启', '开始', '互动', '对话'),
            wait_s=3.8,
        )
        if not trig or trig == 'overlay':
            return FAILED
        self._mg_settle(1.5)
        self._mg_dismiss_intro()
        if not self._mg_is_challenge_hud() or self.appear(POPUP_CONFIRM):
            return FAILED

        if holes:
            hx = sum(spec.pos[0] + h.dx for h in holes) / len(holes)
            hz = sum(spec.pos[1] + h.dz for h in holes) / len(holes)
            hy = sum(spec.pos[2] + h.dy for h in holes) / len(holes)
            self._mg_move_to(spec.plane, (hx, hz, hy), threshold=1.5, allow_fly=False, speed='run', timeout=10.0)

        params = spec.parsed_params()
        tier3 = int(params.get('tier3', spec.target_3star_score or 10) or 10)
        dur_s = min(float(params.get('challengeTime', 80) or 80) + 6.0, 96.0)
        deadline = Timer(dur_s, count=20).start()
        atk_cd = Timer(0.35).start()

        for _ in self.loop(timeout=dur_s + 4.0):
            if deadline.reached():
                break
            if not self._mg_is_challenge_hud() or self.appear(POPUP_CONFIRM):
                break
            if self.field_special_kibo() is not None:
                logger.warning(f'T24 pl={spec.id}: special/shiny kibo detected mid-game, aborting attacks!')
                return SKIP
            goal_txt = ' '.join(r.ocr_text for r in OCR_MG_TOP_LEFT_GOAL.detect_and_ocr(self.device.image))
            prog = parse_progress_pair(goal_txt)
            if prog is not None and prog[0] >= tier3:
                logger.info(f'T24 pl={spec.id}: reached 3★ score {prog[0]}/{tier3}!')
                break
            blobs = detect_t24_yellow_wumi_blobs(self.device.image)
            if blobs and atk_cd.reached():
                bx, _by, _area = blobs[0]
                if abs(bx - 640) > 130 and hasattr(self, 'joystick'):
                    turn_deg = max(-35.0, min(35.0, (bx - 640) * 0.06))
                    self.joystick.camera_turn(turn_deg)
                self.device.click(T24_BASIC_ATTACK_BTN)
                atk_cd.reset()

        self._mg_settle(2.0)
        self._mg_safe_exit()
        return self._mg_claim_all_rewards(spec, require_chest=True)

    def solve_t35_kibo_link(self, spec: MinigameSpec) -> str:
        """奇波好伙伴. Validate the board before touching cards and recheck after each pair."""
        from tasks.explore.minigames.kibo_link import play_board
        from tasks.explore.minigames.runner import find_safe_interact_row

        starts = spec.objects_by_spawner(30054)
        if len(starts) != 1:
            return FAILED
        start = spec.object_world_pos(starts[0])
        self._mg_dismount()
        if not self._mg_move_to(spec.plane, start, threshold=1.8, allow_fly=False, timeout=15.):
            return FAILED
        actions = ('奇波好伙伴', '连连看', '挑战开始', '开始挑战', '调查')
        previous = None
        for _ in self.loop(skip_first=False, timeout=5.):
            if not self.is_in_main() or self.appear(POPUP_CONFIRM):
                return FAILED
            row = find_safe_interact_row(self.device.image, keywords=actions)
            if row and row[0] in actions and row[0] == previous:
                self.device.click(row[1])
                break
            previous = row[0] if row else None
        else:
            return FAILED
        self._mg_settle(1.0)
        self._mg_dismiss_intro()
        self.device.screenshot_interval_set(0.1)
        try:
            return play_board(self, spec, T35_BOARD_ROI)
        finally:
            self.device.screenshot_interval_set()

    def solve_t41_count_cloud(self, spec: MinigameSpec) -> str:
        """
        Type 41 (`数绵羊` / `PageCountCloud`, 4 instances on `101000`):
        Triggers wooden sign/NPC (`6041161`/`6043370`), then taps pure-white `浮云` wool blobs
        (`clickTolerance=32px`) along the rail-camera waves while rejecting brown/grey distractors,
        and claims all spawned chests!
        """
        starts = spec.objects_by_tag('npc', 'board') or spec.objects_by_spawner(6041161, 6043370)
        start_pos = spec.object_world_pos(starts[0]) if starts else spec.pos
        self._mg_move_to(spec.plane, start_pos, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=22.0)
        self._mg_dismount()
        trig = self._mg_trigger_prompt(
            spec,
            keywords=('数浮云', '数绵羊', '开始挑战', '阅读', '调查', '对话'),
            wait_s=3.8,
        )
        if not trig or trig == 'overlay':
            return FAILED
        self._mg_settle(2.0)
        self._mg_dismiss_intro()

        recent_taps: list[tuple[float, int, int]] = []
        rail_deadline = Timer(85.0, count=20).start()
        for _ in self.loop(timeout=90.0):
            if self.is_in_main() or rail_deadline.reached():
                break
            if self.appear(POPUP_CONFIRM) or self.appear(GET_REWARD):
                break
            # A conversation, loading screen or unrecognised overlay may also have white
            # shapes. Only a numeric score on the rail-camera HUD permits a tap.
            score = OCR_T41_SCORE.ocr_single_line(self.device.image).strip()
            if not score.isdecimal():
                continue
            now = _time.monotonic()
            recent_taps = [(t, x, y) for t, x, y in recent_taps if now - t < 0.85]
            blobs = detect_t41_white_sheep_blobs(self.device.image)
            tapped_this_frame = 0
            for cx, cy, _area in blobs:
                if any(math.hypot(cx - rx, cy - ry) < 46.0 for _rt, rx, ry in recent_taps):
                    continue
                self.device.click(ClickButton((cx - 10, cy - 10, cx + 10, cy + 10), name='T41_CLOUD_SHEEP'))
                recent_taps.append((now, cx, cy))
                tapped_this_frame += 1
                if tapped_this_frame >= 3:
                    break

        self._mg_settle(2.0)
        self._mg_safe_exit()
        return self._mg_claim_all_rewards(spec, require_chest=True)
