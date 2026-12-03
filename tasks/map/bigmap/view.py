"""
Where the big map (冒险地图) is looking.

The big map draws the plane's minimap texture, north up, at the zoom of the slider, so the screen is a
linear picture of the texture:

    screen = scale * (u, v) + origin        (u, v) = MapPlane.world_to_map(x, z), texture px

`scale` is screen px per decoded texture px, `origin` the screen position of the texture's top left
corner. Rotated maps (夏露露村, 180) rotate in world_to_map(), the texture itself is drawn as is.
On 新芽山谷 at the opening zoom this is 2.1215 px per metre. The map does not scroll past its texture.

Two ways to find `origin` (and `scale`) on a screenshot, they agree within 2 px:
- match the screen against the plane's texture, assets/map/bigmap/texture/<plane>.webp (generate.py),
  the fast way (~0.17 s, ~0.02 s near a prior). Fails where the map is under the fog of war (black).
- fit the area labels the game writes on the map (MapLabel, OCR, ~4 s) to their known positions.
"""
import os

import cv2
import numpy as np

from alasio.ext import env
from alasio.logger import logger

from module.ocr.keyword import normalize
from tasks.map.keywords import MapLabel

TEXTURE_FOLDER = 'assets/map/bigmap/texture'
SCREEN_CENTRE = (640, 360)
# Screen px per declared map px (world_area.mapSize) at zoom 1.0 of the game. The map opens at
# MapPlane.enter_scale, 0.5 on 新芽山谷: 0.5 * 1.0877 = 0.5438 screen px per texture px = 2.1215 px/m.
SCALE_UNIT = 1.0877

# Screen areas of the big map that are not map: title, map name, X, right column, world map button and its
# clouds, kibo duel and compass buttons, zoom slider, ping and UID, the frame
UI_AREAS = (
    (0, 0, 180, 66),
    (530, 18, 750, 72),
    (1196, 8, 1280, 68),
    (1180, 296, 1280, 545),
    (1050, 540, 1280, 720),
    (880, 672, 1050, 720),
    (52, 506, 145, 695),
    (452, 640, 828, 682),
    (0, 688, 300, 720),
)
FRAME = 8
# The detail panel of a selected marker covers the right of the screen
PANEL_AREA = (868, 0, 1280, 720)
# Pixels darker than this in all channels are the fog of war
FOG_THRESHOLD = 50
# Texture matching acceptance
TEXTURE_SIMILARITY = 0.5
TEXTURE_MARGIN = 0.15
# Area labels: OCR box centre to label point, px
LABEL_TOLERANCE = 12


# Screen px per metre the big map opens with where the formula of default_scale() is off: 弗利斯城邦 opens like
# 新芽山谷 at about 2.1 px/m, not at the 1.78 of its enter_scale (12-03: 丰饶谷地·简易节点 drawn 240, -85 px from the
# player at the landing of 弗利斯城邦, 116.4, 40.2 m away: 2.06 / 2.11 px/m)
# The homestead (701001) opens at 3.95 px/m, not 6.36 (homeicons' capture 12-03 23:14: the texture matches best there,
# 0.837, and the static markers 701301 / 701302 land within 5 px of their icons)
OPEN_PX_PER_M = {101000: 2.09, 701001: 3.95}


def default_scale(plane):
    """
    Args:
        plane (MapPlane):

    Returns:
        float: Screen px per decoded texture px when the big map opens
    """
    if plane.id in OPEN_PX_PER_M:
        return OPEN_PX_PER_M[plane.id] / plane.px_per_m
    return (plane.enter_scale or 0.5) * SCALE_UNIT * plane.map_size[0] / plane.texture_size[0]


class BigmapView:
    def __init__(self, plane, scale, origin, similarity=0., method='', residual=0.):
        """
        Args:
            plane (MapPlane):
            scale (float): Screen px per decoded texture px
            origin (tuple[float, float]): Screen position of the texture's top left corner
            similarity (float): Of the texture match, 0 for a label fit
            method (str): 'texture', 'label', 'predict'
            residual (float): Largest residual of a label fit, px
        """
        self.plane = plane
        self.scale = float(scale)
        self.origin = (float(origin[0]), float(origin[1]))
        self.similarity = float(similarity)
        self.method = method
        self.residual = float(residual)

    def __str__(self):
        x, z = self.centre
        return (f'BigmapView({self.plane.cn}, centre=({x:.1f}, {z:.1f}), '
                f'{self.px_per_m:.3f}px/m, {self.method} {self.similarity:.3f})')

    __repr__ = __str__

    @property
    def px_per_m(self):
        return self.scale * self.plane.px_per_m

    def screen(self, x, z):
        """
        Args:
            x, z: World metres

        Returns:
            tuple[float, float]: Screen position
        """
        u, v = self.plane.world_to_map(x, z)
        return self.scale * u + self.origin[0], self.scale * v + self.origin[1]

    def world(self, x, y):
        """
        Args:
            x, y: Screen position

        Returns:
            tuple[float, float]: World metres (x, z)
        """
        u = (x - self.origin[0]) / self.scale
        v = (y - self.origin[1]) / self.scale
        return self.plane.map_to_world(u, v)

    @property
    def centre(self):
        """World (x, z) at the centre of the screen"""
        return self.world(*SCREEN_CENTRE)

    def moved(self, dx, dy, method='predict'):
        """
        The view after the map content moved by (dx, dy) screen px
        """
        return BigmapView(self.plane, self.scale, (self.origin[0] + dx, self.origin[1] + dy), method=method)

    def clamped(self):
        """
        The map does not scroll past the edges of its texture: the view a drag ends in near an edge.

        Returns:
            BigmapView:
        """
        width, height = self.plane.texture_size
        ox = min(max(self.origin[0], 1280 - self.scale * width), 0)
        oy = min(max(self.origin[1], 720 - self.scale * height), 0)
        return BigmapView(self.plane, self.scale, (ox, oy), similarity=self.similarity, method=self.method,
                          residual=self.residual)

    def at_edge(self, tolerance=3):
        """
        Returns:
            bool: If the map is scrolled to one of its edges, where it cannot centre what it should
        """
        width, height = self.plane.texture_size
        ox, oy = self.origin
        return (ox <= 1280 - self.scale * width + tolerance or ox >= -tolerance
                or oy <= 720 - self.scale * height + tolerance or oy >= -tolerance)

    def contains(self, x, z, area):
        """
        Args:
            x, z: World metres
            area (tuple): Screen area (x1, y1, x2, y2)
        """
        sx, sy = self.screen(x, z)
        return area[0] <= sx <= area[2] and area[1] <= sy <= area[3]


def map_mask(panel=False):
    """
    Returns:
        np.ndarray: uint8 (720, 1280), 255 where the screen shows the map
    """
    mask = np.zeros((720, 1280), dtype=np.uint8)
    mask[FRAME:720 - FRAME, FRAME:1280 - FRAME] = 255
    for x1, y1, x2, y2 in UI_AREAS:
        mask[y1:y2, x1:x2] = 0
    if panel:
        x1, y1, x2, y2 = PANEL_AREA
        mask[y1:y2, x1:x2] = 0
    return mask


def fog_ratio(image, panel=False):
    """
    Returns:
        float: Fraction of the map on screen under the fog of war, black
    """
    mask = map_mask(panel=panel) > 0
    return float((image.max(axis=2)[mask] < FOG_THRESHOLD).mean())


class BigmapTexture:
    """
    Grey texture of a plane, at `image_scale` image px per decoded texture px
    """
    _cache = {}

    def __init__(self, plane):
        file = os.path.join(str(env.PROJECT_ROOT), TEXTURE_FOLDER, f'{plane.id}.webp')
        image = cv2.imread(file, cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise FileNotFoundError(file)
        self.plane = plane
        self.image = image.astype(np.float32)
        self.image_scale = image.shape[1] / plane.texture_size[0]
        # The first search runs at half size
        self.coarse = cv2.resize(self.image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)

    @classmethod
    def get(cls, plane):
        try:
            return cls._cache[plane.id]
        except KeyError:
            texture = cls(plane)
            cls._cache[plane.id] = texture
            return texture


def _subpixel(left, centre, right):
    d = left - 2 * centre + right
    if d == 0:
        return 0.
    return float(np.clip(0.5 * (left - right) / d, -0.5, 0.5))


def locate_texture(image, plane, scale=None, panel=False, prior=None, radius=300):
    """
    Match the screen against the plane's texture.

    Args:
        image (np.ndarray): Screenshot, RGB
        plane (MapPlane):
        scale (float): Screen px per texture px, None for the opening zoom
        panel (bool): If the detail panel covers the right of the screen
        prior (BigmapView): Expected view, e.g. after a drag, to search near it only
        radius (int): Search radius around the prior, screen px

    Returns:
        BigmapView | None: None if the map is not recognisable, e.g. under the fog of war
    """
    if scale is None:
        scale = default_scale(plane)
    texture = BigmapTexture.get(plane)

    grey = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)
    valid = (map_mask(panel=panel) > 0) & (image.max(axis=2) >= FOG_THRESHOLD)
    if valid.sum() < 60000:
        logger.info('Bigmap texture: too little map on screen')
        return None
    grey[~valid] = grey[valid].mean()
    ys, xs = np.nonzero(valid)
    x1, y1, x2, y2 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    template = grey[y1:y2, x1:x2]

    # Coarse search, at half the texture image
    ratio = texture.image_scale * 0.5 / scale
    small = cv2.resize(template, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    th, tw = small.shape
    search = texture.coarse
    offset = (0, 0)
    if prior is not None:
        # Top left of the template in coarse px, as predicted
        u0 = (x1 - prior.origin[0]) / scale * texture.image_scale * 0.5
        v0 = (y1 - prior.origin[1]) / scale * texture.image_scale * 0.5
        pad = radius / scale * texture.image_scale * 0.5
        sx1 = int(max(0, u0 - pad))
        sy1 = int(max(0, v0 - pad))
        sx2 = int(min(search.shape[1], u0 + tw + pad))
        sy2 = int(min(search.shape[0], v0 + th + pad))
        if sx2 - sx1 > tw and sy2 - sy1 > th:
            search = search[sy1:sy2, sx1:sx2]
            offset = (sx1, sy1)
    if search.shape[0] < th or search.shape[1] < tw:
        return None
    result = cv2.matchTemplate(search, small, cv2.TM_CCOEFF_NORMED)
    _, similarity, _, loc = cv2.minMaxLoc(result)
    # Best peak outside of the neighbourhood of the first one
    rx, ry = max(tw // 4, 3), max(th // 4, 3)
    masked = result.copy()
    masked[max(0, loc[1] - ry):loc[1] + ry + 1, max(0, loc[0] - rx):loc[0] + rx + 1] = -1
    second = float(masked.max()) if masked.size else -1.
    if similarity < TEXTURE_SIMILARITY or similarity - second < TEXTURE_MARGIN:
        logger.info(f'Bigmap texture: no match, similarity {similarity:.3f}, second {second:.3f}')
        return None

    # Fine search around the coarse result, at the full texture image
    ratio = texture.image_scale / scale
    large = cv2.resize(template, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    th, tw = large.shape
    cx = (loc[0] + offset[0]) * 2
    cy = (loc[1] + offset[1]) * 2
    pad = 6
    wx1, wy1 = max(0, cx - pad), max(0, cy - pad)
    wx2 = min(texture.image.shape[1], cx + tw + pad)
    wy2 = min(texture.image.shape[0], cy + th + pad)
    window = texture.image[wy1:wy2, wx1:wx2]
    if window.shape[0] < th or window.shape[1] < tw:
        return None
    result = cv2.matchTemplate(window, large, cv2.TM_CCOEFF_NORMED)
    _, fine, _, (px, py) = cv2.minMaxLoc(result)
    dx = _subpixel(result[py, px - 1], result[py, px], result[py, px + 1]) if 0 < px < result.shape[1] - 1 else 0.
    dy = _subpixel(result[py - 1, px], result[py, px], result[py + 1, px]) if 0 < py < result.shape[0] - 1 else 0.
    # Texture px of the template's top left
    u0 = (wx1 + px + dx) / texture.image_scale
    v0 = (wy1 + py + dy) / texture.image_scale
    origin = (x1 - scale * u0, y1 - scale * v0)
    view = BigmapView(plane, scale, origin, similarity=max(similarity, fine), method='texture')
    logger.info(f'Bigmap texture: {view}, coarse {similarity:.3f}, second {second:.3f}, fine {fine:.3f}')
    return view


def plane_labels(plane):
    """
    Returns:
        dict[str, list[MapLabel]]: Labels of the plane by normalised name, some names are written twice
    """
    labels = {}
    for label in MapLabel.instances.values():
        if label.plane_id == plane.id:
            labels.setdefault(normalize(label.cn), []).append(label)
    return labels


def locate_labels(results, plane, scale=None):
    """
    Fit the area labels found by OCR to their positions, screen = scale * (u, v) + origin.

    Args:
        results (list[BoxedResult]): OCR of the screen
        plane (MapPlane):
        scale (float): Screen px per texture px, None for the opening zoom, 0 to fit it too
            (needs two labels)

    Returns:
        BigmapView | None:
    """
    if scale is None:
        scale = default_scale(plane)
    labels = plane_labels(plane)
    # (name, screen x, screen y, u, v), a name written twice gives two candidates
    points = []
    for result in results:
        x, y = result.center
        if any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in UI_AREAS):
            # The map name at the top and the buttons are no labels of the map: 弗利斯城邦 is also an area label of
            # its map, a map all fog (live, 探索度 lv0) was fitted to its own name
            continue
        for label in labels.get(normalize(result.ocr_text), []):
            u, v = plane.world_to_map(*label.position)
            points.append((label.cn, x, y, u, v))
    if not points:
        logger.info('Bigmap labels: no area label on screen')
        return None

    def fit(scale_, members):
        ox = np.mean([p[1] - scale_ * p[3] for p in members])
        oy = np.mean([p[2] - scale_ * p[4] for p in members])
        return ox, oy

    def inliers(scale_, origin):
        return [p for p in points
                if np.hypot(scale_ * p[3] + origin[0] - p[1], scale_ * p[4] + origin[1] - p[2]) <= LABEL_TOLERANCE]

    # Hypotheses: each point alone at the given scale, or each pair of points with a free scale
    hypotheses = []
    if scale:
        for p in points:
            hypotheses.append((scale, fit(scale, [p])))
    else:
        for i, p in enumerate(points):
            for q in points[i + 1:]:
                # Two labels far enough apart on screen to measure the scale
                if p[0] == q[0] or np.hypot(q[1] - p[1], q[2] - p[2]) < 80:
                    continue
                s = np.hypot(q[1] - p[1], q[2] - p[2]) / np.hypot(q[3] - p[3], q[4] - p[4])
                hypotheses.append((s, fit(s, [p, q])))
    # The hypothesis that explains the most labels wins, another one as good but with other label points
    # (a name written twice, nothing else on screen) makes it ambiguous
    tested = []
    for s, origin in hypotheses:
        members = inliers(s, origin)
        tested.append((len(members), s, origin, members))
    if not tested:
        logger.info(f'Bigmap labels: cannot fit the scale on {[p[0] for p in points]}')
        return None
    tested.sort(key=lambda row: -row[0])
    count, s, origin, members = tested[0]
    used = {(p[3], p[4]) for p in members}
    for other in tested[1:]:
        if other[0] < count:
            break
        if {(p[3], p[4]) for p in other[3]} != used:
            logger.info(f'Bigmap labels: ambiguous, {[p[0] for p in points]}')
            return None

    if not scale and len({p[0] for p in members}) >= 2:
        # Least squares on the inliers: x = s * u + ox, y = s * v + oy
        rows, values = [], []
        for p in members:
            rows.append([p[3], 1, 0])
            values.append(p[1])
            rows.append([p[4], 0, 1])
            values.append(p[2])
        (s, ox, oy), *_ = np.linalg.lstsq(np.array(rows), np.array(values), rcond=None)
        origin = (ox, oy)
    else:
        origin = fit(s, members)
    residual = max(np.hypot(s * p[3] + origin[0] - p[1], s * p[4] + origin[1] - p[2]) for p in members)
    view = BigmapView(plane, s, origin, method='label', residual=residual)
    logger.info(f'Bigmap labels: {view}, {[p[0] for p in members]}, residual {residual:.1f}px')
    return view


def _ring(radius1, radius2):
    yy, xx = np.mgrid[-radius2:radius2 + 1, -radius2:radius2 + 1]
    distance = np.hypot(xx, yy)
    return (distance >= radius1) & (distance < radius2)


# Off screen, the map shows the player's arrow in a dark disc at the edge of the screen
PLAYER_RING = _ring(18, 22)


def find_player(image):
    """
    The orange arrow of the player on the big map.

    Args:
        image (np.ndarray): Screenshot, RGB

    Returns:
        tuple[float, float] | None: Screen position, None if not on screen
    """
    r, g, b = image[..., 0], image[..., 1], image[..., 2]
    mask = ((r >= 235) & (g >= 150) & (g <= 215) & (b <= 100)).astype(np.uint8)
    mask &= (map_mask() > 0).astype(np.uint8)
    count, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    radius = PLAYER_RING.shape[0] // 2
    found = []
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        # The arrow body, without the pulsing glow around it that comes in arcs
        if not (40 <= area <= 160 and w <= 24 and h <= 24):
            continue
        cx, cy = (int(round(v)) for v in centroids[i])
        if not (radius <= cx < image.shape[1] - radius and radius <= cy < image.shape[0] - radius):
            continue
        ring = image[cy - radius:cy + radius + 1, cx - radius:cx + radius + 1][PLAYER_RING]
        if ring.mean(axis=0).max() < 90:
            continue
        found.append((area, (float(centroids[i][0]), float(centroids[i][1]))))
    if not found:
        return None
    found.sort(key=lambda row: -row[0])
    return found[0][1]


class NodeIcon:
    """
    The icon of a teleport on the big map: the game's sprite (Teleport.icon_file) on a white disc,
    drawn at 0.67 of its size at any zoom. Markers far from the player show up a moment after the map opens.
    """
    # Screen px per sprite px
    SCALES = (0.66, 0.68)
    SIMILARITY = 0.65
    _cache = {}

    def __init__(self, file):
        data = cv2.imread(os.path.join(str(env.PROJECT_ROOT), file), cv2.IMREAD_UNCHANGED)
        if data is None:
            raise FileNotFoundError(file)
        rgb = cv2.cvtColor(data[:, :, :3], cv2.COLOR_BGR2RGB)
        self.templates = []
        for scale in self.SCALES:
            size = (round(rgb.shape[1] * scale), round(rgb.shape[0] * scale))
            mask = (cv2.resize(data[:, :, 3], size, interpolation=cv2.INTER_AREA) >= 250).astype(np.uint8)
            self.templates.append((cv2.resize(rgb, size, interpolation=cv2.INTER_AREA), cv2.merge([mask] * 3)))

    @classmethod
    def get(cls, file):
        try:
            return cls._cache[file]
        except KeyError:
            icon = cls(file)
            cls._cache[file] = icon
            return icon

    def find(self, image, point, radius=24):
        """
        Args:
            image (np.ndarray): Screenshot, RGB
            point (tuple[float, float]): Where the icon is expected, its centre
            radius (int): Search radius, px

        Returns:
            tuple[float, tuple[float, float]]: Similarity and the centre of the best match
        """
        best = (0., point)
        for template, mask in self.templates:
            h, w = template.shape[:2]
            x1, y1 = int(point[0] - w / 2 - radius), int(point[1] - h / 2 - radius)
            x2, y2 = x1 + w + 2 * radius, y1 + h + 2 * radius
            ox, oy = max(0, x1), max(0, y1)
            crop = image[oy:min(image.shape[0], y2), ox:min(image.shape[1], x2)]
            if crop.shape[0] < h or crop.shape[1] < w:
                continue
            result = cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED, mask=mask)
            result[~np.isfinite(result)] = 0
            _, similarity, _, loc = cv2.minMaxLoc(result)
            if similarity > best[0]:
                best = (float(similarity), (ox + loc[0] + w / 2, oy + loc[1] + h / 2))
        return best
