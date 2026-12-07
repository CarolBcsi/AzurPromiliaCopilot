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

from module.base.button import ClickButton
from module.device.control import TouchBuilder
from module.ocr.ocr import Ocr
from tasks.explore.minigames.data import MinigameObject, MinigameSpec, load_minigames
from tasks.map.world.world import SKIP

# Exact 1280x720 UI coordinates extracted from client 3325092 Unity prefabs (2560x1440 Canvas * 0.5)
T16_JOIN_SUBMIT_BTN = ClickButton((940, 569, 1205, 619), name='T16_JOIN_SUBMIT_BTN')
T16_PLACE_BTN = ClickButton((886, 435, 991, 540), name='T16_PLACE_BTN')
T16_FINISH_EXIT_BTN = ClickButton((436, 508, 605, 548), name='T16_FINISH_EXIT_BTN')
T16_FINISH_RETRY_BTN = ClickButton((680, 508, 849, 548), name='T16_FINISH_RETRY_BTN')

T18_LEFT_BLUE_BTN = ClickButton((120, 540, 210, 630), name='T18_LEFT_BLUE_BTN')
T18_RIGHT_PINK_BTN = ClickButton((1070, 540, 1160, 630), name='T18_RIGHT_PINK_BTN')
T18_PAUSE_BTN = ClickButton((1186, 14, 1226, 54), name='T18_PAUSE_BTN')
T18_SETTLE_EXIT_BTN = ClickButton((367, 518, 637, 568), name='T18_SETTLE_EXIT_BTN')
T18_SETTLE_RETRY_BTN = ClickButton((651, 518, 921, 568), name='T18_SETTLE_RETRY_BTN')

T24_BASIC_ATTACK_BTN = ClickButton((1128, 582, 1184, 638), name='T24_BASIC_ATTACK_BTN')

# pageKiboLinkGame (bid=337916): pathLine centered at (640, 360), size (585, 490) -> (347, 115, 933, 605)
T35_BOARD_ROI = (340, 110, 940, 610)
T35_RESET_BTN = ClickButton((1133, 305, 1233, 405), name='T35_RESET_BTN')

# PageCountCloud (bid=336972): img_score top-right (1014..1180, 12..88), img_Slider bottom (352..928, 652..720)
T41_PLAYFIELD_ROI = (80, 115, 1200, 635)
OCR_T41_SCORE = Ocr((1060, 18, 1245, 92), name='OCR_T41_SCORE')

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


def resolve_music_chart(music_db: dict, track_name: str) -> list[tuple[float, int, float]]:
    """
    Resolve a `T18 花灵演奏` `noteTrackName` to its sorted `[(hit_s, note_type, duration_s), ...]` list.
    Handles `Jenga_BPM102` (empty stub asset) -> `jenga` (`beatgame_06`, 66 notes @ BPM 102) per
    `music_game_config.asset` (`bid=198590`).
    """
    candidates = [track_name]
    if track_name == 'Jenga_BPM102':
        candidates.extend(['jenga', 'beatgame_06'])
    elif track_name:
        candidates.append(track_name.lower())
    candidates.append('P3_BeatGame_T_115')
    for key in candidates:
        entry = music_db.get(key)
        notes = entry.get('notes') if isinstance(entry, dict) else None
        if notes:
            return sorted((float(n[0]), int(n[1]), float(n[2])) for n in notes)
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
    """
    Map active tiles of a `height × width` `pageKiboLinkGame` board to `(cx, cy)` screen centers
    and cluster their inner icon patches into `1..n_species` even-parity species IDs.
    Automatically checks top-down vs bottom-up row indexing against `disabled`.
    """
    x1, y1, x2, y2 = roi
    cell_w = (x2 - x1) / float(width)
    cell_h = (y2 - y1) / float(height)

    def _tile_score(r_screen: int, c_screen: int) -> float:
        cx = int(round(x1 + (c_screen + 0.5) * cell_w))
        cy = int(round(y1 + (r_screen + 0.5) * cell_h))
        patch = image[max(0, cy - 12):cy + 12, max(0, cx - 12):cx + 12]
        return float(patch.mean()) + float(patch.std())

    flip_y = False
    if disabled:
        score_normal = sum(_tile_score(r, c) for r, c in disabled if 0 <= r < height and 0 <= c < width)
        score_flip = sum(_tile_score(height - 1 - r, c) for r, c in disabled if 0 <= r < height and 0 <= c < width)
        if score_flip < score_normal - 15.0:
            flip_y = True

    centers: dict[tuple[int, int], tuple[int, int]] = {}
    active_cells: list[tuple[int, int]] = []
    feats: list[np.ndarray] = []
    for r in range(height):
        sr = (height - 1 - r) if flip_y else r
        for c in range(width):
            cx = int(round(x1 + (c + 0.5) * cell_w))
            cy = int(round(y1 + (sr + 0.5) * cell_h))
            centers[(r, c)] = (cx, cy)
            if (r, c) in disabled:
                continue
            crop = image[max(0, cy - 11):cy + 11, max(0, cx - 11):cx + 11]
            if crop.size == 0 or float(crop.std()) < 14.0:
                continue
            lab = cv2.cvtColor(crop, cv2.COLOR_RGB2LAB).astype(np.float32)
            small = cv2.resize(lab, (8, 8), interpolation=cv2.INTER_AREA).reshape(-1)
            active_cells.append((r, c))
            feats.append(small)

    grid = [[0] * width for _ in range(height)]
    if len(active_cells) < 2:
        return grid, centers
    if len(active_cells) % 2 == 1:
        active_cells.pop()
        feats.pop()

    mat = np.stack(feats, axis=0)
    k_groups = max(1, min(int(n_species), len(active_cells) // 2))
    used = [False] * len(active_cells)
    pairs: list[tuple[int, int, np.ndarray]] = []
    dists = np.linalg.norm(mat[:, None, :] - mat[None, :, :], axis=2)
    np.fill_diagonal(dists, np.inf)
    order = np.argsort(dists, axis=None)
    for flat_idx in order:
        i = int(flat_idx // len(active_cells))
        j = int(flat_idx % len(active_cells))
        if i >= j or used[i] or used[j]:
            continue
        used[i] = True
        used[j] = True
        pairs.append((i, j, 0.5 * (mat[i] + mat[j])))
        if len(pairs) * 2 == len(active_cells):
            break

    pair_vecs = np.stack([p[2] for p in pairs], axis=0)
    labels = list(range(len(pairs)))
    if len(pairs) > k_groups:
        clusters = [[idx] for idx in range(len(pairs))]
        while len(clusters) > k_groups:
            best_d = math.inf
            best_ab = (0, 1)
            c_means = [pair_vecs[idxs].mean(axis=0) for idxs in clusters]
            for a in range(len(clusters)):
                for b in range(a + 1, len(clusters)):
                    d = float(np.linalg.norm(c_means[a] - c_means[b]))
                    if d < best_d:
                        best_d = d
                        best_ab = (a, b)
            a, b = best_ab
            clusters[a].extend(clusters[b])
            clusters.pop(b)
        for cid, idxs in enumerate(clusters, start=1):
            for p_idx in idxs:
                labels[p_idx] = cid
    else:
        labels = [idx + 1 for idx in range(len(pairs))]

    for p_idx, (i, j, _vec) in enumerate(pairs):
        sp_id = int(labels[p_idx])
        r1, c1 = active_cells[i]
        r2, c2 = active_cells[j]
        grid[r1][c1] = sp_id
        grid[r2][c2] = sp_id
    return grid, centers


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
        from tasks.explore.minigames.runner import FORBIDDEN_DIALOG_WORDS, OCR_MG_FULL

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
        if trig is None:
            return self._mg_claim_all_rewards(spec, require_chest=True)
        self._mg_settle(1.4)

        params = spec.parsed_params()
        is_active_jenga = params.get('IsActiveJenga') == '1'
        rows = OCR_MG_FULL.detect_and_ocr(self.device.image)
        joined = ' '.join(r.ocr_text for r in rows)
        if any(bad in joined for bad in FORBIDDEN_DIALOG_WORDS):
            logger.warning(f'T{spec.type:02d} pl={spec.id}: forbidden keyword in join page {joined[:80]!r}, aborting')
            self._mg_safe_exit()
            return SKIP
        if '不足' in joined:
            logger.info(f'T{spec.type:02d} pl={spec.id}: insufficient Yuni/totems ({joined[:60]!r}), skipping')
            self._mg_safe_exit()
            return SKIP
        if not is_active_jenga:
            clicked_join = False
            for r in rows:
                t = str(r.ocr_text or '').replace(' ', '')
                if any(k in t for k in ('搭建', '开始', '提交', '确认', '挑战')) and len(t) <= 8:
                    self.device.click(r.button)
                    clicked_join = True
                    break
            if not clicked_join and not self.is_in_main():
                self.device.click(T16_JOIN_SUBMIT_BTN)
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
            fallback_drop = Timer(2.35).start()
            game_deadline = Timer(75.0, count=20).start()

            for _ in self.loop(timeout=80.0):
                if self.is_in_main() or game_deadline.reached() or drops >= max_drops:
                    break
                cur_img = self.device.image
                if drops >= 3 and drop_cd.reached():
                    f_rows = OCR_MG_FULL.detect_and_ocr(cur_img)
                    f_txt = ' '.join(r.ocr_text for r in f_rows)
                    finish_words = ('挑战成功', '挑战结束', '再来一次', '重新开始', '退出挑战', '最高纪录')
                    if any(k in f_txt for k in finish_words):
                        break
                now = _time.monotonic()
                cx = detect_t16_carrier_x(prev_img, cur_img) if prev_img is not None else None
                prev_img = cur_img.copy()
                if cx is not None:
                    samples.append((now, cx))
                    if len(samples) > 5:
                        samples = samples[-5:]
                if drop_cd.reached() and (
                    should_drop_t16_block(samples, x_tower=640.0, lead_s=lead_s, tol_px=22.0)
                    or fallback_drop.reached()
                ):
                    self.device.click(T16_PLACE_BTN)
                    drops += 1
                    samples.clear()
                    drop_cd.reset()
                    fallback_drop.reset()

            if self.is_in_main():
                break
            f_rows = OCR_MG_FULL.detect_and_ocr(self.device.image)
            f_txt = ' '.join(r.ocr_text for r in f_rows)
            if ('挑战失败' in f_txt or '未达成' in f_txt) and retry < 2:
                logger.info(f'T{spec.type:02d} pl={spec.id}: retry #{retry + 1} via T16_FINISH_RETRY_BTN')
                self.device.click(T16_FINISH_RETRY_BTN)
                self._mg_settle(1.8)
                continue
            self.device.click(T16_FINISH_EXIT_BTN)
            self._mg_settle(1.5)
            break

        self._mg_safe_exit()
        return self._mg_claim_all_rewards(spec, require_chest=True)

    def solve_t18_flower_music(self, spec: MinigameSpec) -> str:
        """
        Type 18 (`花灵演奏`, 12 instances, 3★ score = `10100`):
        Plays the exact game-data beatmap (`P3_BeatGame_T_115` or `Jenga_BPM102 -> jenga`) using
        frame-synced `TouchBuilder` single/dual/hold taps on `(165, 585)` & `(1115, 585)`.
        """
        from tasks.explore.minigames.runner import OCR_MG_FULL

        starts = spec.objects_by_tag('base') or spec.objects_by_spawner(6021180, 6041161, 6040100)
        start_pos = spec.object_world_pos(starts[0]) if starts else spec.pos
        self._mg_move_to(spec.plane, start_pos, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=22.0)
        self._mg_dismount()
        trig = self._mg_trigger_prompt(
            spec,
            keywords=('演奏', '歌唱', '花灵', '挑战', '开启', '开始', '对话', '互动'),
            wait_s=3.8,
        )
        if trig is None:
            return self._mg_claim_all_rewards(spec, require_chest=True)
        self._mg_settle(1.6)
        self._mg_dismiss_intro()

        track_name = spec.parsed_params().get('noteTrackName', 'P3_BeatGame_T_115')
        notes = resolve_music_chart(load_minigames().get('music', {}), track_name)
        chords = group_music_chords(notes)
        if not chords:
            self._mg_safe_exit()
            return SKIP

        if hasattr(self.device, 'screenshot_interval_set'):
            self.device.screenshot_interval_set(0.1)
        try:
            first_hit_s = chords[0][0]
            wait_spawn = Timer(8.5, count=12).start()
            t0 = None
            baseline_patch = None
            for _ in self.loop(timeout=10.0):
                img = self.device.image
                staff = img[230:350, 720:1180]
                if baseline_patch is None:
                    baseline_patch = staff.astype(np.int16)
                    continue
                diff = float(np.abs(staff.astype(np.int16) - baseline_patch).mean())
                if diff >= 14.0:
                    t0 = _time.monotonic() - max(0.0, first_hit_s - 1.72)
                    break
                if wait_spawn.reached():
                    break
            if t0 is None:
                t0 = _time.monotonic()

            lx, ly = 165, 585
            rx, ry = 1115, 585
            idx = 0
            total_dur = chords[-1][0] + chords[-1][3] + 3.5
            song_end = _time.monotonic() + total_dur
            while idx < len(chords) and _time.monotonic() < song_end:
                hit_s, do_l, do_r, hold_s = chords[idx]
                now = _time.monotonic() - t0
                rem = hit_s - now
                if rem > 0.32:
                    self.device.screenshot()
                    continue
                wait_ms = max(0, int(round(rem * 1000)))
                hold_ms = max(55, int(round(hold_s * 1000))) if hold_s > 0.05 else 50
                if hasattr(self.device, 'stuck_record_clear'):
                    self.device.stuck_record_clear()
                tb = TouchBuilder(self.device, contact=0)
                if wait_ms > 0:
                    tb.wait(wait_ms)
                if do_l and do_r:
                    tb.down(lx, ly).down(rx, ry, contact=1).commit().wait(hold_ms).up().up(contact=1).commit().send()
                elif do_l:
                    tb.down(lx, ly).commit().wait(hold_ms).up().commit().send()
                elif do_r:
                    tb.down(rx, ry).commit().wait(hold_ms).up().commit().send()
                idx += 1
        finally:
            if hasattr(self.device, 'screenshot_interval_set'):
                self.device.screenshot_interval_set()

        self._mg_settle(2.8)
        if not self.is_in_main():
            s_rows = OCR_MG_FULL.detect_and_ocr(self.device.image)
            for r in s_rows:
                txt = str(r.ocr_text or '').replace(' ', '')
                if txt in ('退出', '离开', '确认', '完成'):
                    self.device.click(r.button)
                    break
            else:
                self.device.click(T18_SETTLE_EXIT_BTN)
            self._mg_settle(1.6)
        self._mg_safe_exit()
        return self._mg_claim_all_rewards(spec, require_chest=True)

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
        if trig is None:
            return self._mg_claim_all_rewards(spec, require_chest=True)
        self._mg_settle(1.5)
        self._mg_dismiss_intro()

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
        """
        Type 35 (`奇波好伙伴` / 连连看, 5 instances on `101000`, `10×8` and `11×8`):
        Clusters active Kibo tiles on `pageKiboLinkGame` and executes exact `<=2`-bend BFS matches
        in ~15s (`<< tier3 = 80..120s`), re-reading remaining tiles if any pair did not clear.
        """
        starts = spec.objects_by_spawner(30054, 6041161, 6040100)
        start_pos = spec.object_world_pos(starts[0]) if starts else spec.pos
        self._mg_move_to(spec.plane, start_pos, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=22.0)
        self._mg_dismount()
        trig = self._mg_trigger_prompt(
            spec,
            keywords=('奇波', '伙伴', '连连', '挑战', '开启', '开始', '对话', '互动', '调查'),
            wait_s=3.8,
        )
        if trig is None:
            return self._mg_claim_all_rewards(spec, require_chest=True)
        self._mg_settle(2.4)
        self._mg_dismiss_intro()

        params = spec.parsed_params()
        bw = int(params.get('boardWidth', 10) or 10)
        bh = int(params.get('boardHeight', 8) or 8)
        disabled = parse_t35_disabled_cells(params.get('disabledCells', ''))
        amounts = [int(x) for x in params.get('cardAmountsStr', '').split(',') if x.strip().isdigit() and int(x) > 0]
        n_species = len(amounts) if amounts else 8

        for pass_idx in range(6):
            self.device.screenshot()
            if self.is_in_main():
                break
            grid, centers = cluster_t35_board_icons(
                self.device.image, width=bw, height=bh, disabled=disabled, n_species=n_species
            )
            active_cnt = sum(1 for row in grid for v in row if v > 0)
            if active_cnt == 0:
                break
            moves = solve_lianliankan_board(grid)
            logger.info(f'T35 pl={spec.id} pass={pass_idx + 1}: active={active_cnt}, planned_moves={len(moves)}')
            if not moves:
                self.device.click(T35_RESET_BTN)
                self._mg_settle(1.2)
                continue
            for (r1, c1), (r2, c2) in moves:
                x1, y1 = centers[(r1, c1)]
                x2, y2 = centers[(r2, c2)]
                self.device.click(ClickButton((x1 - 8, y1 - 8, x1 + 8, y1 + 8), name=f'T35_{r1}_{c1}'))
                self._mg_settle(0.18)
                self.device.click(ClickButton((x2 - 8, y2 - 8, x2 + 8, y2 + 8), name=f'T35_{r2}_{c2}'))
                self._mg_settle(0.22)
            self._mg_settle(0.8)

        self._mg_settle(2.0)
        self._mg_safe_exit()
        return self._mg_claim_all_rewards(spec, require_chest=True)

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
            keywords=('绵羊', '浮云', '数', '挑战', '开启', '开始', '阅读', '调查', '对话', '互动'),
            wait_s=3.8,
        )
        if trig is None:
            return self._mg_claim_all_rewards(spec, require_chest=True)
        self._mg_settle(2.0)
        self._mg_dismiss_intro()

        recent_taps: list[tuple[float, int, int]] = []
        rail_deadline = Timer(85.0, count=20).start()
        for _ in self.loop(timeout=90.0):
            if self.is_in_main() or rail_deadline.reached():
                break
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
