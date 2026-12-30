"""
The kibo picker of 快捷编队 (the list a slot's kibo opens): who each cell is, at which level, and the kibo of each slot.

A cell shows the kibo's pixel sprite (pet.petPixelIcon) on a pedestal and a label under it: its name with 显示名字 on,
"Lv.N" with it off, 家园中 / 骑乘中 instead of either while the kibo works in the homestead or is ridden. The labels are
small and the stream blurs them (柔风鹰 -> 柔风, 夜蝠 -> 夜, 冰灵仔 -> 南灵仔, two-character names often vanish), so the
species is told by its sprite (assets/home/ranch/kibo, dev_tools/ranch_sprites.py), the label only narrows the
candidates; the level is a digit read right of "Lv.". The slots on top show the same sprite a little smaller and the
level on a badge below it; an empty slot shows a grey placeholder that matches no sprite.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from module.ocr.ocr import Digit

# Cells: 3 rows of 10, the label's middle at (x, y)
KIBO_CELL_X0 = 145
KIBO_CELL_DX = 110
KIBO_CELL_Y = (412, 520, 630)
# The sprite stands above the label
CELL_SPRITE_TOP, CELL_SPRITE_BOTTOM, CELL_SPRITE_HALF = 75, 5, 50
CELL_SPRITE_SCALE = 0.7
# The slots: their kibo sprite and the level badge under it
SLOT_SPRITE_X = (503, 710, 910)
SLOT_SPRITE_AREA = (110, 225)
SLOT_SPRITE_LEFT, SLOT_SPRITE_RIGHT = 70, 50
SLOT_SPRITE_SCALE = 0.65
SLOT_LEVEL = ((505, 209, 545, 229), (707, 186, 750, 206), (910, 211, 950, 231))
# A sprite match this good is the species, when the next species is this far behind
SPRITE_SURE = 0.68
SPRITE_MARGIN = 0.06
# Most right ones match at 0.75-0.95: below it the log line of the house shows the match
SPRITE_NOTE = 0.75
# A lit (own) cell matching one of the squad's own kibo this well, this far ahead of the others, is that kibo
# (12-21: 0.37-0.58 for the right one, 0.09-0.29 for the others and for cells of other kibo)
OWN_SURE = 0.33
OWN_MARGIN = 0.08
# Spread of the pixels above a pedestal below which the cell is empty
CELL_EMPTY_STD = 15
# Sprites kept from the half-size search for the full-size one
COARSE_KEEP = 10
# The slot being edited, its glow behind the kibo: the wanted species this good is on it
SLOT_EDITED_SURE = 0.5
# A slot sprite this good is a kibo, below it the slot is empty
SLOT_SURE = 0.7
# told_apart(): px whose colour differs by more than this between two sprites, so many of them, and how far off their
# colours may be on the screen: 11 to 18 for the right one, 34 to 42 for the other (seven cells, one of them NO.13A)
TOLD_DIFFER = 40
TOLD_PX = 40
TOLD_SURE = 25
TOLD_LEAD = 1.6
# Where the sprites stand: on 23 lists (570 kibo of 130 species) the middle of a sprite was 48 to 59 px from the left of
# its cell window, its feet 62 to 75 px from the top. Looked at as far as here, in px
STAND_X = (44, 64)
STAND_Y = (58, 78)
# house_scores(): the picture at a quarter of its size with every sprite, then the best ones around their best place at
# half and at full size. Sprites kept and how far behind the best one on each of the two. The px next to the place are
# looked at, and those next to the best of them, so many times
STAND_STEPS = ((2, 60, 0.6), (1, 10, 0.2))
STAND_MOVES = 3
# The label: a name stands light on a dark pill, 家园中 and 骑乘中 (JP 農園内, 騎乗中) dark on a light one. Share of the
# px that are light, and dark: 0.48-0.61 and 0.02-0.08 on 188 busy ones, 0-0.28 and 0.33 or more on 940 names
LABEL_HALF = (34, 9)
LABEL_LIGHT, LABEL_DARK = 185, 110
LABEL_BUSY = (0.4, 0.2)
LABEL_NAME = (0.34, 0.25)
# The kibo of the squad whose list it is stand dimmed before a blue glow: how much more green and blue than red the
# edges of their cells are, 38 to 42 on 29 of them, at most 2 on 2,300 others
LIT_EDGE = (45, 49)
LIT_COLOUR = 20
# The pill of a busy kibo hides the feet of its sprite from here on, px from the top of the cell window
PILL_TOP = 62
# Lead over the next species above the pill, 木灵朵 before 风灵朵 has 0.055
PILL_MARGIN = 0.04
# How many of the best are compared again, the right one was the first or its twin on all 59 that were not sure
PILL_KEEP = 4
HOME_WORDS = ('家园',)
RIDE_WORDS = ('骑乘',)

OCR_KIBO_LEVELS = [
    [Digit((KIBO_CELL_X0 + c * KIBO_CELL_DX - 4, KIBO_CELL_Y[r] - 11, KIBO_CELL_X0 + c * KIBO_CELL_DX + 30,
            KIBO_CELL_Y[r] + 11), name=f'OCR_KIBO_LEVEL_{r}_{c}') for c in range(10)]
    for r in range(3)
]
OCR_SLOT_LEVELS = [Digit(area, name=f'OCR_TEAM_KIBO_LEVEL_{i}') for i, area in enumerate(SLOT_LEVEL, 1)]


def cell_xy(row: int, col: int) -> Tuple[int, int]:
    return KIBO_CELL_X0 + col * KIBO_CELL_DX, KIBO_CELL_Y[row]


@lru_cache(maxsize=1)
def fighters() -> Dict[int, str]:
    """species id -> name of every kibo that can be carried (a KiboSpecial of tier > 0) and has a sprite"""
    from tasks.combat.keywords import KiboSpecial
    from tasks.home.ranch import sprite
    from tasks.kibo.keywords import KiboSpecies
    out = {}
    for ident in KiboSpecial.instances:
        species = KiboSpecies.instances.get(ident)
        if species is None or not species.rarity or not species.cn:
            continue
        if sprite(ident) is not None:
            out[ident] = species.cn
    return out


@lru_cache(maxsize=1)
def jp_names() -> Dict[int, str]:
    """species id -> JP name of the kibo that can be carried"""
    from tasks.kibo.keywords import KiboSpecies
    return {i: KiboSpecies.instances[i].jp for i in fighters() if KiboSpecies.instances[i].jp}


@lru_cache(maxsize=None)
def _template(species: int, scale: float):
    from tasks.home.ranch import sprite
    image = sprite(species)
    if image is None:
        return None
    w, h = round(image.shape[1] * scale), round(image.shape[0] * scale)
    rgb = cv2.resize(image[:, :, :3], (w, h), interpolation=cv2.INTER_AREA)
    mask = (cv2.resize(image[:, :, 3], (w, h), interpolation=cv2.INTER_AREA) > 200).astype(np.uint8)
    return rgb, cv2.merge([mask, mask, mask])


def sprite_scores(window: np.ndarray, candidates: Iterable[int], scale: float,
                  coarse: int = COARSE_KEEP) -> List[Tuple[float, int]]:
    """
    (match, species) of the candidates' sprites in the window, best first. Many candidates are first matched at half
    size and only the best `coarse` of them at full size (a 218-sprite search costs a tenth of the full one).
    """
    candidates = list(candidates)
    if coarse and len(candidates) > coarse:
        small = cv2.resize(window, (window.shape[1] // 2, window.shape[0] // 2), interpolation=cv2.INTER_AREA)
        rough = _scores(small, candidates, scale / 2)
        candidates = [ident for _, ident in rough[:coarse]]
    return _scores(window, candidates, scale)


def _scores(window: np.ndarray, candidates: Iterable[int], scale: float) -> List[Tuple[float, int]]:
    out = []
    for ident in candidates:
        t = _template(ident, scale)
        if t is None:
            continue
        rgb, mask = t
        if rgb.shape[0] >= window.shape[0] or rgb.shape[1] >= window.shape[1]:
            continue
        result = cv2.matchTemplate(window, rgb, cv2.TM_CCOEFF_NORMED, mask=mask)
        result[~np.isfinite(result)] = 0
        out.append((float(result.max()), ident))
    out.sort(reverse=True)
    return out


@lru_cache(maxsize=1)
def twins() -> Dict[int, Tuple[int, ...]]:
    """species -> the species drawn with the very same sprite (火花雀 and 小火球, 加多利 and 木钉), lowest id first"""
    import hashlib
    import os
    from alasio.ext import env
    from tasks.home.ranch import SPRITE_FOLDER
    groups = {}
    for ident in sorted(fighters()):
        with open(os.path.join(str(env.PROJECT_ROOT), SPRITE_FOLDER, f'{ident}.webp'), 'rb') as f:
            groups.setdefault(hashlib.md5(f.read()).hexdigest(), []).append(ident)
    return {ident: tuple(group) for group in groups.values() for ident in group}


def _same_name_lead(scores: List[Tuple[float, int]], names: Dict[int, str]) -> float:
    """How far the best match leads the best one of another kibo (twins share a sprite, they count as one)"""
    if not scores:
        return 0.0
    best, ident = scores[0]
    group = set(twins().get(ident, (ident,)))
    other = next((s for s, i in scores[1:] if names.get(i) != names.get(ident) and i not in group), 0.0)
    return best - other


def _twin_pick(ident: int, narrowed: Sequence[int]) -> int:
    """Of species sharing one sprite: the one the label names, else the lowest id (the common catchable one)"""
    group = twins().get(ident, (ident,))
    named = [i for i in group if i in narrowed]
    return named[0] if named else group[0]


def label_candidates(text: str, names: Dict[int, str]) -> List[int]:
    """
    Species a label can be, best guesses first: its exact name, names with one wrong character, names sharing two
    characters with it (柔风 -> 柔风鹰), names sharing one (夜 -> 夜蝠, 小夜蝠 ...); [] for a label that says nothing.
    """
    from tasks.kibo.name_votes import split_look
    text = split_look(text)[1]
    if not text:
        return []
    exact = [i for i, n in names.items() if n == text]
    if not exact:
        # the JP client labels kibo by their JP names
        exact = [i for i, n in jp_names().items() if n == text and i in names]
    if exact:
        return exact
    near = [i for i, n in names.items() if len(n) == len(text) and sum(a != b for a, b in zip(n, text)) <= 1]
    share2 = [i for i, n in names.items() if i not in near and len(set(n) & set(text)) >= min(2, len(set(text)))]
    return near + share2


def sure_of(scores: Sequence[Tuple[float, int]], sure: float = SPRITE_SURE) -> int:
    """
    Args:
        scores: (match, species) of all sprites, best first
        sure: The match it has to have

    Returns:
        int: The species of the picture, the lowest id of twins, 0 if it is not clear
    """
    if scores and scores[0][0] >= sure and _same_name_lead(scores, fighters()) >= SPRITE_MARGIN:
        return _twin_pick(scores[0][1], ())
    return 0


def identify(window: np.ndarray, text: str, names: Optional[Dict[int, str]] = None,
             scale: float = CELL_SPRITE_SCALE, scores: Sequence[Tuple[float, int]] = ()) -> Tuple[int, float]:
    """
    The species of a cell from its sprite, the label narrowing the candidates first.

    Args:
        window: the area of the cell's sprite
        text: the label read with 显示名字 on ('' when blurred away, 家园中 / 骑乘中 for a busy kibo)
        scores: of house_scores(), all sprites are searched here only if they do not tell it

    Returns:
        (species id, match), (0, match) if unsure
    """
    names = names if names is not None else fighters()
    clean = '' if label_busy(text) else text
    narrowed = label_candidates(clean, names)
    if narrowed:
        near = sprite_scores(window, narrowed, scale)
        if near and near[0][0] >= SPRITE_SURE and (len(narrowed) == 1 or _same_name_lead(near, names) >= 0.03):
            return _twin_pick(near[0][1], narrowed), near[0][0]
    if scores and sure_of(scores):
        return _twin_pick(scores[0][1], narrowed), scores[0][0]
    scores = sprite_scores(window, names, scale)
    if scores and scores[0][0] >= SPRITE_SURE and _same_name_lead(scores, names) >= SPRITE_MARGIN:
        return _twin_pick(scores[0][1], narrowed), scores[0][0]
    return 0, scores[0][0] if scores else 0.0


@lru_cache(maxsize=4)
def _sprite_matrix(scale: float):
    """
    All sprites as rows of one matrix, each with its feet in the middle of the last line: (species, height, width,
    the three colours without their mean (0 outside the mask) and of length 1, masks).
    """
    idents = [i for i in fighters() if _template(i, scale) is not None]
    sprites = [_template(i, scale) for i in idents]
    height = max(rgb.shape[0] for rgb, _ in sprites)
    width = max(rgb.shape[1] for rgb, _ in sprites)
    colours = np.zeros((len(idents), height, width, 3), np.float32)
    masks = np.zeros((len(idents), height, width), np.float32)
    for n, (rgb, mask) in enumerate(sprites):
        h, w = rgb.shape[:2]
        x = (width - w) // 2
        inside = mask[:, :, 0] > 0
        plain = rgb.astype(np.float32) * inside[..., None]
        plain -= plain.sum(axis=(0, 1)) / inside.sum() * inside[..., None]
        colours[n, height - h:, x:x + w] = plain / max(float(np.sqrt((plain ** 2).sum())), 1e-6)
        masks[n, height - h:, x:x + w] = inside
    colours = np.ascontiguousarray(np.moveaxis(colours, -1, 0)).reshape(3, len(idents), -1)
    return idents, height, width, colours, masks.reshape(len(idents), -1)


def _with_squares(picture: np.ndarray) -> np.ndarray:
    """The three colours of a picture and the sum of their squares: (4, height, width), float"""
    picture = picture.astype(np.float32)
    return np.stack([*cv2.split(picture), cv2.transform(picture * picture, np.ones((1, 3), np.float32))])


def _patches(picture: np.ndarray, ys: np.ndarray, xs: np.ndarray, height: int, width: int) -> np.ndarray:
    """The parts of a _with_squares() picture whose feet stand at (y, x): (4, *ys.shape, height * width)"""
    views = np.lib.stride_tricks.sliding_window_view(picture, (height, width), axis=(1, 2))
    return np.stack([plane[ys - height, xs - width // 2].reshape(*ys.shape, -1) for plane in views])


def _masked_match(patches: np.ndarray, colours: np.ndarray, masks: np.ndarray) -> np.ndarray:
    """
    TM_CCOEFF_NORMED with a mask.

    Args:
        patches: of _patches(), (4, patches, size) for every sprite with every patch, (4, sprites, patches, size) for
            each sprite with its own
        colours: (3, sprites, size) of _sprite_matrix()
        masks: (sprites, size)

    Returns:
        np.ndarray: (sprites, patches)
    """
    def put(sprites, plane):
        return sprites @ plane.T if plane.ndim == 2 else np.matmul(plane, sprites[:, :, None])[:, :, 0]

    count = masks.sum(axis=1, keepdims=True)
    top, spread = 0, put(masks, patches[3])
    for colour, plane in zip(colours, patches):
        top = top + put(colour, plane)
        spread = spread - put(masks, plane) ** 2 / count
    return np.where(spread > 1, top / np.sqrt(np.maximum(spread, 1)), 0)


def house_scores(image: np.ndarray, cells: Sequence[Tuple[int, int]],
                 scale: float = CELL_SPRITE_SCALE) -> Dict[Tuple[int, int], List[Tuple[float, int]]]:
    """
    The sprites of a whole house in one go. sprite_scores() does it cell by cell with a call for each sprite, 600 cells
    took 4 minutes on a busy host (12-30). The kibo stand at one place of their cells, so each sprite is laid on the few
    places where it can be, all of them in one product of matrices.

    Args:
        image: Screenshot, RGB
        cells: (row, col) of those with a kibo
        scale: of the sprites

    Returns:
        dict[tuple, list[tuple]]: cell -> (match, species) as sprite_scores() has them, best first
    """
    if not cells:
        return {}
    corner = {(r, c): (cell_xy(r, c)[1] - CELL_SPRITE_TOP, cell_xy(r, c)[0] - CELL_SPRITE_HALF) for r, c in cells}
    # Room for the widest sprite, a multiple of the first step
    pad = 40
    high, wide = CELL_SPRITE_TOP + CELL_SPRITE_BOTTOM + pad, 2 * CELL_SPRITE_HALF + pad
    pictures = {n: image[y - pad:y + high, x - pad:x + wide] for n, (y, x) in corner.items()}

    def picture(cell, step):
        part = pictures[cell]
        if step > 1:
            part = cv2.resize(part, (part.shape[1] // step, part.shape[0] // step), interpolation=cv2.INTER_AREA)
        return _with_squares(part)

    step = 4
    idents, height, width, colours, masks = _sprite_matrix(scale / step)
    ys, xs = (axis.ravel() for axis in np.meshgrid(
        np.arange((pad + STAND_Y[0]) // step, (pad + STAND_Y[1]) // step + 1),
        np.arange((pad + STAND_X[0]) // step, (pad + STAND_X[1]) // step + 1), indexing='ij'))
    patches = np.concatenate([_patches(picture(cell, step), ys, xs, height, width) for cell in cells], axis=1)
    match = _masked_match(patches, colours, masks).reshape(len(idents), len(cells), len(ys))
    down, right = (axis.ravel() for axis in np.meshgrid(np.arange(-1, 2), np.arange(-1, 2), indexing='ij'))
    out = {}
    for n, cell in enumerate(cells):
        best, place = match[:, n].max(axis=1), match[:, n].argmax(axis=1)
        y, x, before, lines = ys[place], xs[place], step, np.arange(len(idents))
        for size, keep, behind in STAND_STEPS:
            order = np.argsort(-best)[:keep]
            order = order[best[order] >= best[order[0]] - behind]
            lines, y, x, best = lines[order], y[order] * before // size, x[order] * before // size, best[order] * 0 - 1
            _, height, width, colours, masks = _sprite_matrix(scale / size)
            part, moving, before = picture(cell, size), np.arange(len(lines)), size
            for _ in range(STAND_MOVES):
                around = _patches(part, y[moving, None] + down, x[moving, None] + right, height, width)
                found = _masked_match(around, colours[:, lines[moving]], masks[lines[moving]])
                place = found.argmax(axis=1)
                best[moving] = found.max(axis=1)
                y[moving] += down[place]
                x[moving] += right[place]
                moving = moving[(down[place] != 0) | (right[place] != 0)]
                if not len(moving):
                    break
        out[cell] = sorted(((float(b), idents[k]) for b, k in zip(best, lines)), reverse=True)
    return out


def busy_species(window: np.ndarray, scores: Sequence[Tuple[float, int]]) -> int:
    """
    A kibo behind 家园中: its label is wider and higher than a name and hides the feet of the sprite, so 木灵朵, 加杜 or
    尾火羊 match at 0.56 to 0.68 only. The best sprites are compared again above the label.

    Args:
        scores: of the cell by house_scores()

    Returns:
        int: species id, 0 if not clear
    """
    out = []
    for _, ident in scores[:PILL_KEEP]:
        rgb, mask = _template(ident, CELL_SPRITE_SCALE)
        height, best = rgb.shape[0], 0.0
        for feet in range(max(STAND_Y[0], height), STAND_Y[1] + 1):
            rows = min(height, PILL_TOP - (feet - height))
            if rows < height // 3:
                continue
            strip = window[feet - height:feet - height + rows]
            match = cv2.matchTemplate(strip, rgb[:rows], cv2.TM_CCOEFF_NORMED, mask=mask[:rows])
            match[~np.isfinite(match)] = 0
            best = max(best, float(match.max()))
        out.append((best, ident))
    out.sort(reverse=True)
    if out and out[0][0] >= SPRITE_SURE and _same_name_lead(out, fighters()) >= PILL_MARGIN:
        return _twin_pick(out[0][1], ())
    return 0


def told_apart(window: np.ndarray, ident: int, others: Sequence[int], scale: float = CELL_SPRITE_SCALE) -> int:
    """
    Of species whose sprites differ in the colour of a part only, 苗鸡 and its other form (NO.12 with green leaves,
    12A with brown ones): the match is as good with either, so only the pixels that differ are looked at.

    Args:
        ident: one of them
        others: the others
        scale: of the sprites in the window

    Returns:
        int: The one whose colours are there, 0 if that is not clear: another colouring of either, a dimmed cell
    """
    template = _template(ident, scale)
    result = cv2.matchTemplate(window, template[0], cv2.TM_CCOEFF_NORMED, mask=template[1])
    result[~np.isfinite(result)] = 0
    x, y = cv2.minMaxLoc(result)[3]
    away = {}
    for one in others:
        rgb, mask = _template(one, scale)
        if rgb.shape != template[0].shape:
            return 0
        differ = (np.abs(rgb.astype(int) - template[0]).max(axis=2) > TOLD_DIFFER) & (mask[:, :, 0] > 0)
        if int(differ.sum()) < TOLD_PX:
            return 0
        shown = window[y:y + rgb.shape[0], x:x + rgb.shape[1]].astype(int)
        for species, picture in ((ident, template[0]), (one, rgb)):
            off = float(np.abs(shown - picture)[differ].mean())
            away[species] = max(away.get(species, 0.0), off)
    best, second = sorted(away, key=away.get)[:2]
    return best if away[best] <= TOLD_SURE and away[best] * TOLD_LEAD <= away[second] else 0


def identify_own(window: np.ndarray, level: int, own: Sequence[Tuple[str, int]],
                 names: Optional[Dict[int, str]] = None, text: str = '') -> int:
    """
    A lit cell of the list: the kibo the squad of the list carries are drawn dimmed under a glow, their sprite
    matches at 0.55-0.6 only. Told among the squad's own kibo (from its slots) of the same level: by the label if it
    names one, the sprites are too close to each other (0.37 for the right one, 0.34 for the next; on 12-25 two of three
    were not told and the squad was given other kibo).

    Returns:
        int: species id, 0 if none of them
    """
    names = names if names is not None else fighters()
    wanted = {n for n, lv in own if n and (not level or not lv or lv == level)}
    candidates = [i for i, n in names.items() if n in {n for n, _ in own if n}]
    labelled = [i for i in label_candidates(text, names) if i in candidates]
    told = {names.get(i) for i in label_candidates(text, names)}
    if labelled and len(told) == 1:
        return labelled[0] if told <= wanted else 0
    scores = sprite_scores(window, candidates, CELL_SPRITE_SCALE, coarse=0)
    if not scores or names.get(scores[0][1]) not in wanted or scores[0][0] < OWN_SURE:
        return 0
    if told and names.get(scores[0][1]) not in told:
        # the label names a kibo no slot was read with
        return 0
    if _same_name_lead(scores, names) < OWN_MARGIN and len({names.get(i) for _, i in scores}) > 1:
        return 0
    return scores[0][1]


def house_line(cells: Dict[Tuple[int, int], Tuple[str, int, bool, float]]) -> str:
    """
    One house for the log, its three rows from left to right: the species and level of each place, `-` for an empty
    one (those at the end of a row are left out), `?` for a kibo that was not told, 家 for one at work in the
    homestead. Level 0: being ridden, or the level was not read. The match of the sprite is added behind every `?`
    (a good one there means two species too close to each other) and behind a species that matched poorly, a wrong one
    would be there.

    Args:
        cells: (row, col) -> name, level, at work in the homestead, match of the sprite (0 if the species does not
            come from it: not looked at, or told by the slots of the squad)

    >>> house_line({(0, 0): ('蓬尾狐', 80, False, 0.83), (0, 2): ('', 31, False, 0.54), (1, 0): ('', 0, True, 0.0)})
    '蓬尾狐80 - ?31~0.54 | 家 | -'
    """
    rows = []
    for row in range(3):
        last = max((c for r, c in cells if r == row), default=0)
        places = []
        for col in range(last + 1):
            if (row, col) not in cells:
                places.append('-')
                continue
            name, level, home, match = cells[(row, col)]
            place = f'家{name}' if home else f'{name or "?"}{level}'
            places.append(f'{place}~{match:.2f}' if match and (not name or match < SPRITE_NOTE) else place)
        rows.append(' '.join(places))
    return ' | '.join(rows)


def cell_occupied(image: np.ndarray, row: int, col: int) -> bool:
    """A kibo stands on the cell: its sprite is drawn, an empty cell shows a bare pedestal (std 4-9 against 25+)"""
    x, y = cell_xy(row, col)
    crop = image[y - 70:y - 25, x - 30:x + 30]
    return crop.size > 0 and float(crop.std()) > CELL_EMPTY_STD


def cell_window(image: np.ndarray, row: int, col: int) -> np.ndarray:
    x, y = cell_xy(row, col)
    return image[y - CELL_SPRITE_TOP:y + CELL_SPRITE_BOTTOM, x - CELL_SPRITE_HALF:x + CELL_SPRITE_HALF]


def slot_window(image: np.ndarray, slot: int) -> np.ndarray:
    x = SLOT_SPRITE_X[slot - 1]
    return image[SLOT_SPRITE_AREA[0]:SLOT_SPRITE_AREA[1], x - SLOT_SPRITE_LEFT:x + SLOT_SPRITE_RIGHT]


def slot_kibo(image: np.ndarray, slot: int, candidates: Optional[Sequence[int]] = None) -> Tuple[int, int]:
    """
    The kibo a slot carries in 快捷编队.

    Returns:
        (species id, level), (0, 0) for an empty slot
    """
    names = fighters()
    scores = sprite_scores(slot_window(image, slot), candidates or names, SLOT_SPRITE_SCALE)
    if not scores or scores[0][0] < SLOT_SURE:
        return 0, 0
    return _twin_pick(scores[0][1], ()), int(OCR_SLOT_LEVELS[slot - 1].ocr_single_line(image) or 0)


def slot_shows(image: np.ndarray, slot: int, name: str) -> bool:
    """
    If a slot shows kibo `name`. The slot being edited glows behind its kibo, its sprite matches at 0.59-0.65 only
    (0.85+ otherwise, 12-21), so the wanted species is checked alone against a lower bar.
    """
    names = fighters()
    wanted = [i for i, n in names.items() if n == name]
    window = slot_window(image, slot)
    best = max((s for scale in (0.6, SLOT_SPRITE_SCALE) for s, _ in sprite_scores(window, wanted, scale, coarse=0)),
               default=0.0)
    return best >= SLOT_EDITED_SURE


def cell_lit(image: np.ndarray, row: int, col: int) -> bool:
    """If the kibo of the cell is one of the squad whose list is on show: dimmed, before a blue glow"""
    x, y = cell_xy(row, col)
    near, far = LIT_EDGE
    edge = np.concatenate([image[y - 45:y - 15, x - far:x - near], image[y - 45:y - 15, x + near:x + far]])
    red, green, blue = edge.reshape(-1, 3).mean(axis=0)
    return float(green + blue) / 2 - float(red) > LIT_COLOUR


def label_shown(image: np.ndarray, row: int, col: int) -> str:
    """
    What the label of a cell is, by its colours, without reading it.

    Returns:
        str: 'busy' for 家园中 or 骑乘中, 'name' for a name, '' if it looks like neither
    """
    x, y = cell_xy(row, col)
    dx, dy = LABEL_HALF
    label = image[y - dy:y + dy + 1, x - dx:x + dx + 1]
    light = float((label.min(axis=2) > LABEL_LIGHT).mean())
    dark = float((label.max(axis=2) < LABEL_DARK).mean())
    if light >= LABEL_BUSY[0] and dark <= LABEL_BUSY[1]:
        return 'busy'
    return 'name' if light <= LABEL_NAME[0] and dark >= LABEL_NAME[1] else ''


def label_busy(text: str) -> str:
    """'home' for 家园中 (JP 農園内), 'ride' for 骑乘中 (騎乗中), '' otherwise"""
    from module.base.words import has_word
    text = text or ''
    if any(w in text for w in HOME_WORDS) or has_word(text, '家园中'):  # cn-only: JP by has_word
        return 'home'
    if any(w in text for w in RIDE_WORDS) or has_word(text, '骑乘中'):
        return 'ride'
    return ''
