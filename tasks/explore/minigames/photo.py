"""Plan relative drags for a selected 寻觅潜影 camera on the 1280×720 viewfinder."""

import cv2
import numpy as np

# Absolute offsets from the selected view. The runner checks the actual framing
# before touching the shutter, including on the opening frame.
_GRID = (
    (0, 0), (-100, 55), (0, 55), (100, 55), (100, 0), (-100, 0),
    (-100, -55), (0, -55), (100, -55),
)
_LOW = ((195, -35), (195, 40), (195, 100), (100, 100), (0, 100), (-100, 100),
        (-195, 100), (-195, 40), (-195, -35))


def _alert(image):
    """The small red exclamation point moves with the hidden crate, below the heading."""
    r, g, b = cv2.split(image[190:630, :1020].astype(np.int16))
    mask = ((r > 169) & (r - g > 80) & (r - b > 75) & (g < 134)).astype(np.uint8)
    # The viewfinder bracket sometimes cuts across the gap above the dot.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((10, 2), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    hits = []
    for x, y, w, h, area in stats[1:]:
        if 4 <= w <= 15 and 18 <= h <= 46 and 2 <= h / w <= 5 and area > 0.30 * h * w:
            hits.append((x + w / 2, 190 + y + h * 1.65))
    return hits[0] if len(hits) == 1 else None


def _shaded_crate(image):
    """A pale or partly occluded alert is only a clue. Verify the crate under it."""
    r, g, b = cv2.split(image[195:635, :1020].astype(np.int16))
    mask = ((r > 120) & (r - g > 46) & (r - b > 55) & (g < 150)).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    hits = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (2 <= w <= 11 and 5 <= h <= 25 and 1.15 <= h / w <= 6 and area >= 0.50 * w * h):
            continue
        if not 45 <= x < 975:
            continue
        # PL20245 has a 15 px crate in shade. PL20247 has a 28 px crate with
        # the alert partly obscured by the viewfinder. Check both apparent sizes.
        cx = x + w // 2
        for width, drop in ((15, 15), (28, 35)):
            cy = 195 + round(y + h / 2) + drop
            half = width // 2
            region = gray[cy - half:cy + half, cx - half:cx + half]
            floor = gray[cy + half:cy + width, cx - half:cx + half]
            cap = region[:width // 4]
            face = region[width // 4:3 * width // 4]
            if cap.mean() < 85 or face.mean() > 78 or (face < 40).sum() < 8:
                continue
            if cap.mean() - face.mean() >= 27 and floor.mean() - face.mean() >= 25:
                hits.append((cx, cy, width))
    return hits[0] if len(hits) == 1 else None


def _crate(image):
    """Look for the two dark openings of the small wood-coloured moving target."""
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    _, _, stats, centres = cv2.connectedComponentsWithStats((gray < 64).astype(np.uint8))
    hits = []
    for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (4 <= w <= 20 and 3 <= h <= w < 2 * h and area >= 0.45 * w * h):
            continue
        x, y = round(cx), round(cy)
        if not (40 <= x < 1010 and 192 < y < 665):
            continue
        # A smaller notch diagonally down and left of the largest opening,
        # and a warm wooden surround. Branches or sunflowers alone fail one of these.
        notch = gray[y + 1:y + round(1.1 * w), x - round(1.6 * w):x - round(0.5 * w)]
        if np.mean(notch < 85) < 0.05:
            continue
        patch = image[y - round(1.7 * w):y + w, x - round(1.7 * w):x + round(1.1 * w)]
        r, g, b = cv2.split(patch.astype(np.int16))
        wood = (r - g > 10) & (g - b > 8) & (r > 110) & (g > 75) & (b > 45)
        if wood.mean() >= 0.65:
            hits.append((x - w / 3, y - w / 3))
    return hits[0] if len(hits) == 1 else None


def _chick(image):
    """62053: the rounded lime-green chick can start partly below the controls."""
    hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, (31, 104, 161), (46, 225, 249))
    _, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    hits = [(x, y) for (_, _, w, h, area), (x, y) in zip(stats[1:], centres[1:])
            if 40 <= w <= 115 and 27 <= h <= 94 and 1 <= w / h < 2
            and area > 0.52 * w * h and y > 190 and x < 1010]
    return hits[0] if len(hits) == 1 else None


def _offset(spec, image):
    targets = spec.objects_by_tag('2')
    if not targets or getattr(image, 'shape', ()) != (720, 1280, 3):
        return None
    if targets[0].spawner == 30050:
        subject = _alert(image)
        sx, sy = 1.55, 2.55
        if subject is None:
            # 20245: (-100, 55) moved the crate from (454,575) to (589,431).
            subject = _crate(image)
            sx, sy = 1.35, 2.62
        if subject is None:
            shaded = _shaded_crate(image)
            if shaded:
                subject = shaded[:2]
                if shaded[2] == 28:
                    sx, sy = 1.55, 2.55
    elif targets[0].spawner == 6040020:
        # 62053 camera 4: (419,687) to (556,507) under that same drag.
        subject = _chick(image)
        sx, sy = 1.37, 3.27
    else:
        return None
    if subject:
        x, y = subject
        return round((x - 640) / sx), round((y - 360) / sy)
    return None


def photo_pan_steps(spec, image, *, latest=None):
    """The exclamation mark can appear mid-pan. Insert bounded corrections, then resume the scan."""
    current = (0, 0)
    visited = set()
    corrections = 0
    for target in (*_GRID, *_LOW):
        if target in visited:
            continue
        yield target[0] - current[0], target[1] - current[1]
        visited.add(target)
        current = target
        if corrections >= 4:
            continue
        if target != (0, 0):
            if latest is None:
                continue
            image = latest()
        delta = _offset(spec, image)
        if not delta or max(map(abs, delta)) < 5:
            continue
        x, y = current[0] + delta[0], current[1] + delta[1]
        if (x, y) in visited or abs(x) > 350 or abs(y) > 180:
            continue
        yield delta
        corrections += 1
        visited.add((x, y))
        current = x, y
