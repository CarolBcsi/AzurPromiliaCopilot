"""Read-only, fixed-North local mini-map registration at native 1280x720.

Geometry fitted to the raw world_idle_01/02 and world_after_map_01 captures.
The map is translucent: neither one strong edge nor the surrounding HUD is
evidence of terrain motion. No atlas, heading, player position or route here.
"""

import math

import cv2
import numpy as np

from .vision import classify


CENTER_XY = (132, 114)
RIM_RADIUS = 77
INNER_RADIUS, OUTER_RADIUS = 20, 64
MAX_REFERENCE_AGE_S = 5.0
_SEARCH = 16  # A peak on the boundary is not verified.
_HALF = 8
_GRID = 12
_Y, _X = np.ogrid[-RIM_RADIUS:RIM_RADIUS + 1, -RIM_RADIUS:RIM_RADIUS + 1]
_R2 = _X**2 + _Y**2
_ANNULUS = (_R2 >= INNER_RADIUS**2) & (_R2 <= OUTER_RADIUS**2)


def _terrain(rgb):
    x, y = CENTER_XY
    r = RIM_RADIUS
    tile = rgb[y-r:y+r+1, x-r:x+r+1]
    # Exclude bright glyphs and their outlines in *both* observations. Erosion
    # makes the mask apply to the entire patch, not just its center pixel.
    glyph = cv2.dilate((tile.min(axis=2) > 168).astype(np.uint8),
                       np.ones((7, 7), np.uint8))
    valid = (_ANNULUS & (glyph == 0)).astype(np.uint8)
    kernel = np.ones((2 * _HALF + 1, 2 * _HALF + 1), np.uint8)
    # The live walk pair changes the scene behind the translucent map. Local
    # red-blue contrast keeps the land/water edge while suppressing luminance
    # and broad scenery gradients. Excluded HUD pixels cannot color the blur.
    chroma = tile[:, :, 0].astype(np.float32) - tile[:, :, 2]
    weights = cv2.GaussianBlur(valid.astype(np.float32), (0, 0), 4)
    background = cv2.GaussianBlur(chroma * valid, (0, 0), 4) / np.maximum(weights, 1e-5)
    return (chroma - background) * valid, cv2.erode(valid, kernel)


def _votes(reference, current):
    tile, usable = reference
    live, visible = current
    h, s, r = _HALF, _SEARCH, RIM_RADIUS
    textured = 0
    votes = []
    for y in range(r - 48, r + 49, _GRID):
        for x in range(r - 48, r + 49, _GRID):
            if not usable[y, x]:
                continue
            patch = tile[y-h:y+h+1, x-h:x+h+1]
            if patch.std(axis=(0, 1)).max() < 7:
                continue
            textured += 1
            search = live[y-h-s:y+h+s+1, x-h-s:x+h+s+1]
            scores = cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED)
            _, peak, _, (px, py) = cv2.minMaxLoc(scores)
            dx, dy = px - s, py - s
            if peak < 0.82 or max(abs(dx), abs(dy)) >= s or not visible[y+dy, x+dx]:
                continue
            # Inspect even invalid runner-up locations: the outline of the
            # usable region must not disambiguate repetitive terrain.
            scores[max(0, py-2):py+3, max(0, px-2):px+3] = -1
            if peak - scores.max() < 0.07:
                continue
            votes.append((dx, dy, peak, (x >= r, y >= r)))
    return textured, votes


def _refine(reference, current, dx, dy):
    """Refine an already unique integer match; require three independent sectors."""
    tile, usable = reference
    live, visible = (np.roll(v, (-dy, -dx), axis=(0, 1)) for v in current)
    overlap = usable & visible  # The outer invalid margin excludes wrapped pixels.
    fits = []
    for ys in (slice(0, RIM_RADIUS), slice(RIM_RADIUS, None)):
        for xs in (slice(0, RIM_RADIUS), slice(RIM_RADIUS, None)):
            src, dst, mask = tile[ys, xs], live[ys, xs], overlap[ys, xs]
            if mask.sum() < 80 or src[mask != 0].std() < 7:
                continue
            try:
                score, warp = cv2.findTransformECC(
                    src, dst, np.eye(2, 3, dtype=np.float32), cv2.MOTION_TRANSLATION,
                    (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 30, 1e-4), mask, 3)
            except cv2.error:  # Flat or nonconvergent sector.
                continue
            correction = warp[:, 2]
            if score >= 0.95 and np.max(np.abs(correction)) <= 0.85:
                fits.append(correction)
    if len(fits) < 3:
        return None
    fits = np.array(fits)
    agree = fits[np.linalg.norm(fits - np.median(fits, axis=0), axis=1) <= 0.20]
    if len(agree) < 3:
        return None
    return np.round(np.median(agree, axis=0) + [dx, dy], 3).tolist()


def track(reference_rgb, current_rgb, *, reference_time: float, current_time: float) -> dict:
    """Compare two uint8 RGB screenshots, oldest first, without caching either.

    Times are capture times in seconds on the same monotonic clock, not times
    assigned when processing cached images. Caller must use the same device,
    zoom and fixed-North mode. On success map_delta_px=[dx,dy] describes where
    reference terrain appeared in the current frame (+right,+down), NOT player
    motion. Stationary means no resolved whole-pixel translation. The optional
    map_delta_subpx is a finer estimate with the same sign and units. Confidence
    is scored patch support, not a probability; rejected deltas are always None.
    """
    result = dict(status="rejected", reason=None, map_delta_px=None, map_delta_subpx=None, confidence=0.0,
                  geometry=dict(frame_wh=[1280, 720], center_xy=list(CENTER_XY),
                                rim_radius_px=RIM_RADIUS, terrain_radii_px=[INNER_RADIUS, OUTER_RADIUS]),
                  textured_patches=0, unique_patches=0, supporting_patches=0)
    if not (math.isfinite(reference_time) and math.isfinite(current_time)
            and 0 < current_time - reference_time <= MAX_REFERENCE_AGE_S):
        return dict(result, reason="stale_or_unordered_reference")
    for name, frame in (("reference", reference_rgb), ("current", current_rgb)):
        if not isinstance(frame, np.ndarray) or frame.shape != (720, 1280, 3) or frame.dtype != np.uint8:
            return dict(result, reason=name + "_invalid_rgb")
        if classify(frame)["page"] != "world":
            return dict(result, reason=name + "_not_world")

    reference, current = _terrain(reference_rgb), _terrain(current_rgb)
    textured, votes = _votes(reference, current)
    result.update(textured_patches=textured, unique_patches=len(votes))
    if textured < 5:
        return dict(result, reason="insufficient_texture")
    if len(votes) < 5:
        return dict(result, reason="no_unique_match")

    def supporters(v):
        return [w for w in votes if max(abs(w[0]-v[0]), abs(w[1]-v[1])) <= 1]

    cluster = max((supporters(v) for v in votes), key=lambda group: (len(group), sum(w[2] for w in group)))
    count = len(cluster)
    result["supporting_patches"] = count
    if (count < 5 or count < 0.65 * len(votes) or count < 0.55 * textured
            or len({w[3] for w in cluster}) < 3):
        return dict(result, reason="insufficient_consensus")
    dx, dy = (int(np.rint(np.median([v[i] for v in cluster]))) for i in (0, 1))
    confidence = sum(v[2] for v in cluster) / textured
    return dict(result, status="stationary" if (dx, dy) == (0, 0) else "translated",
                reason="terrain_consensus", map_delta_px=[dx, dy], confidence=round(confidence, 4),
                map_delta_subpx=_refine(reference, current, dx, dy))
