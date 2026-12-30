"""
Runtime matching of the assets.

The assets are declared in assets/**/asset.py, the files the asset manager of
Alasio generates: an `Asset` holds one or more `Template`, each template is an
image cropped from a screenshot with its area, average color, search area and
click area. This module owns how they are matched at runtime, it only reads the
declaration (the data) of an asset.

Usage, in a task:
    from assets.login.asset import LOGIN_START
    if self.appear_then_click(LOGIN_START, interval=3):
        continue
"""
import os

import cv2
import numpy as np

from alasio.assets.template import Asset, Template
from alasio.assets.template.template import MatchResult
from alasio.base.image.color import color_similarity, get_color, rgb2luma
from alasio.base.image.imfile import crop, image_load, image_size
from alasio.base.op import Area, Point
from alasio.ext import env
from alasio.logger import logger

from module.base.lang import game_lang, on_lang_change

DEFAULT_SIMILARITY = 0.85
DEFAULT_COLORDIFF = 30
DEFAULT_SEARCH_OUTSET = 20


def asset_lang():
    """
    Languages of the templates to load: the shared ones ('') and the ones of the current game.

    Returns:
        tuple[str, str]:
    """
    return '', game_lang()


def to_area(value):
    if value is None:
        return None
    if isinstance(value, Area):
        return value
    return Area(tuple(value))


def white_mask(image, threshold=215):
    """
    Args:
        image: RGB image
        threshold (int): A pixel is white if all of its channels reach this

    Returns:
        np.ndarray: uint8 image, 255 where the pixel is near white
    """
    return np.where(image.min(axis=2) >= threshold, np.uint8(255), np.uint8(0))


# Light a glyph keeps in match_template_glyph(): what is so much darker than its bright parts is background. White text
# keeps 185 to 255, a gray icon starts lower. Between the two limits whatever the template
GLYPH_DEPTH = 70
GLYPH_FLOOR = (110, 185)
# The place found must be drawn this strong, as a share of the template: a faint pattern of a sky has the shape of
# anything. White letters on a sky of 235 have .28
GLYPH_CONTRAST = 0.15
# Places without that contrast looked at before giving up
GLYPH_PLACES = 5


def least_channel(image):
    """
    Args:
        image: RGB image

    Returns:
        np.ndarray: uint8, how white a pixel is: the least of its channels. image.min(axis=2), 16 times as fast
    """
    r, g, b = cv2.split(image)
    return cv2.min(cv2.min(r, g), b)


class TemplateState:
    """
    One template of an asset with its matching parameters resolved
    (template level > asset level > default)
    """

    def __init__(self, asset: Asset, template: Template):
        self.file = Template.construct_filename(
            asset.path, asset.name, lang=template.lang, frame=template.frame)
        self.lang = template.lang
        self.frame = template.frame
        self.area: Area = to_area(template.area)
        self.color = tuple(template.color)

        # search area
        search = to_area(template.search)
        if search is None:
            search = to_area(asset.search)
        if search is None:
            search = self.area.outset(DEFAULT_SEARCH_OUTSET)
        self.search: Area = search

        # click area
        button = to_area(template.button)
        if button is None or button == self.area:
            asset_button = to_area(asset.button)
            button = asset_button if asset_button is not None else self.area
        self.button: Area = button

        similarity = template.similarity
        if similarity is None:
            similarity = asset.similarity
        self.similarity = DEFAULT_SIMILARITY if similarity is None else similarity

        colordiff = template.colordiff
        if colordiff is None:
            colordiff = asset.colordiff
        self.colordiff = DEFAULT_COLORDIFF if colordiff is None else colordiff

        # match method, by the name of the function declared on the asset
        methods = ('match_template', 'match_color', 'match_template_color',
                   'match_template_luma', 'match_template_luma_color', 'match_template_white',
                   'match_template_glyph', 'match_template_luma_glyph')
        default = 'match_template_luma_color'
        name = getattr(template.__dict__.get('match'), '__name__', default)
        if name == default or name not in methods:
            # the template declares nothing special, the asset may
            name = getattr(asset.__dict__.get('match'), '__name__', default)
        self.method = name if name in methods else default

        self._image = None
        self._image_luma = None
        self._image_white = {}
        self._image_glyph = None

    def __str__(self):
        return f'TemplateState({self.file})'

    @property
    def image(self):
        if self._image is None:
            file = os.path.join(str(env.PROJECT_ROOT), self.file)
            self._image = image_load(file)
        return self._image

    @property
    def image_luma(self):
        if self._image_luma is None:
            self._image_luma = rgb2luma(self.image)
        return self._image_luma

    def image_white(self, threshold):
        """
        The template reduced to its near-white pixels, see match_template_white()
        """
        try:
            return self._image_white[threshold]
        except KeyError:
            image = white_mask(self.image, threshold)
            self._image_white[threshold] = image
            return image

    @property
    def image_glyph(self):
        """
        Returns:
            tuple[np.ndarray, int]: The template with only the light of its glyph left, and the floor that is taken off,
                see match_template_glyph()
        """
        if self._image_glyph is None:
            light = least_channel(self.image)
            low, high = GLYPH_FLOOR
            floor = int(min(max(np.percentile(light, 97) - GLYPH_DEPTH, low), high))
            self._image_glyph = cv2.subtract(light, floor), floor
        return self._image_glyph

    def release(self):
        self._image = None
        self._image_luma = None
        self._image_white = {}
        self._image_glyph = None

    def _search_area(self, image, search=None) -> Area:
        """
        Args:
            image:
            search: None for the search area of the template,
                'full' for the full image,
                int for area.outset(int),
                (x, y) for area.outset_xy,
                (x1, y1, x2, y2) for the given area
        """
        res = image_size(image)
        if search is None:
            area = self.search
        elif isinstance(search, str):
            area = Area.from_size(res)
        elif isinstance(search, (int, float)):
            area = self.area.outset(int(search))
        elif len(search) == 2:
            area = self.area.outset_xy(tuple(search))
        else:
            # Only an area given by the caller may count from the far edge with a negative number
            return to_area(search).to_positive(res).limit_in_screen(res)
        # A search area grown around a template at the screen edge reaches below 0, that is outside, not
        # "from the far edge": to_positive() would turn -2 into 718 and the crop would be empty
        return area.limit_in_screen(res)

    def _false(self, **kwargs):
        return MatchResult(match=False, area=self.area, button=self.button, **kwargs)

    def match_color(self, image, colordiff=None) -> MatchResult:
        """
        Compare the average color of the template area, the cheapest check.
        Use it on a fixed area that just changes its color, never on a movable one.
        """
        colordiff = self.colordiff if colordiff is None else colordiff
        color = get_color(image, self.area)
        diff = color_similarity(color, self.color)
        if diff > colordiff:
            return self._false(colordiff=diff)
        return MatchResult(match=True, area=self.area, button=self.button, colordiff=diff)

    def match_template(self, image, similarity=None, search=None, luma=True, colordiff=None) -> MatchResult:
        """
        Args:
            image: Screenshot in RGB
            similarity (float): 0 to 1
            search: See _search_area()
            luma (bool): True to match on the luma channel, 2.5~3x faster than matching on RGB
            colordiff (int | None): Also check the average color of the matched area if given
        """
        similarity = self.similarity if similarity is None else similarity
        search = self._search_area(image, search)
        cropped = crop(image, search, copy=False)
        template = self.image_luma if luma else self.image
        if luma:
            cropped = rgb2luma(cropped)

        height, width = cropped.shape[:2]
        t_height, t_width = template.shape[:2]
        if width < t_width or height < t_height:
            return self._false(error=MatchResult.ERROR_IMAGE_TOO_SMALL)

        res = cv2.matchTemplate(template, cropped, cv2.TM_CCOEFF_NORMED)
        _, sim, _, point = cv2.minMaxLoc(res)
        if sim < similarity:
            return self._false(similarity=sim)

        move = Point(point) + search.upperleft - self.area.upperleft
        area = self.area.move(move)
        button = self.button.move(move)
        if colordiff is not None:
            color = get_color(image, area)
            diff = color_similarity(color, self.color)
            if diff > colordiff:
                return MatchResult(match=False, area=area, move=move, button=button,
                                   similarity=sim, colordiff=diff)
            return MatchResult(match=True, area=area, move=move, button=button,
                               similarity=sim, colordiff=diff)
        return MatchResult(match=True, area=area, move=move, button=button, similarity=sim)

    def match_template_white(self, image, similarity=None, search=None, threshold=215) -> MatchResult:
        """
        Match the shape of a white glyph only: the template and the screenshot are both
        reduced to their near-white pixels first.

        For white icons drawn over the 3D scene, where a template with its background baked in
        stops matching when the place or the time of day changes. The template has to come from
        a screenshot with a dark background; on a white page the glyph has no shape left and
        nothing matches.

        Args:
            image: Screenshot in RGB
            similarity (float): 0 to 1
            search: See _search_area()
            threshold (int): A pixel is white if all of its channels reach this
        """
        similarity = self.similarity if similarity is None else similarity
        search = self._search_area(image, search)
        cropped = white_mask(crop(image, search, copy=False), threshold)
        template = self.image_white(threshold)

        height, width = cropped.shape[:2]
        t_height, t_width = template.shape[:2]
        if width < t_width or height < t_height:
            return self._false(error=MatchResult.ERROR_IMAGE_TOO_SMALL)
        # A flat template or a flat search area has no shape to compare
        if not template.any() or template.all() or not cropped.any() or cropped.all():
            return self._false(similarity=0.)

        res = cv2.matchTemplate(template, cropped, cv2.TM_CCOEFF_NORMED)
        _, sim, _, point = cv2.minMaxLoc(res)
        if not sim >= similarity:
            return self._false(similarity=float(sim))

        move = Point(point) + search.upperleft - self.area.upperleft
        return MatchResult(match=True, area=self.area.move(move), move=move, button=self.button.move(move),
                           similarity=float(sim))

    def match_template_glyph(self, image, similarity=None, search=None) -> MatchResult:
        """
        Match a white or light gray glyph whatever is behind it, a sky too: the first choice for text and icons that
        are see-through over a scene, a film or changing art.

        Everything darker than the glyph becomes black, in the template and on the screenshot, so a scene behind it is
        gone. What is as light as the glyph keeps its shades: the letters still stand out of a pale sky, where
        match_template_white() sees one white area. No use for dark text, or for colored icons: they have no white.

        Args:
            image: Screenshot in RGB
            similarity (float): 0 to 1
            search: See _search_area()
        """
        similarity = self.similarity if similarity is None else similarity
        search = self._search_area(image, search)
        template, floor = self.image_glyph
        cropped = crop(image, search, copy=False)
        height, width = cropped.shape[:2]
        t_height, t_width = template.shape[:2]
        if width < t_width or height < t_height:
            return self._false(error=MatchResult.ERROR_IMAGE_TOO_SMALL)
        cropped = cv2.subtract(least_channel(cropped), floor)
        # A flat template or a flat search area has no shape to compare
        if not template.any() or not cropped.any():
            return self._false(similarity=0.)

        res = cv2.matchTemplate(template, cropped, cv2.TM_CCOEFF_NORMED)
        contrast = GLYPH_CONTRAST * template.std()
        for _ in range(GLYPH_PLACES):
            _, sim, _, (x, y) = cv2.minMaxLoc(res)
            if sim < similarity:
                return self._false(similarity=float(sim))
            if cropped[y:y + t_height, x:x + t_width].std() >= contrast:
                break
            res[y, x] = -1
        else:
            return self._false(similarity=0.)

        move = Point((x, y)) + search.upperleft - self.area.upperleft
        return MatchResult(match=True, area=self.area.move(move), move=move, button=self.button.move(move),
                           similarity=float(sim))

    def match_template_luma_glyph(self, image, similarity=None, search=None) -> MatchResult:
        """
        match_template() on luma, then match_template_glyph(): for the title, the X and the arrow of a page and the
        icons of the HUD. The first also finds them dimmed under a guide or while they fade in, the second
        on any background
        """
        luma = self.match_template(image, similarity=similarity, search=search)
        if luma:
            return luma
        # A lower similarity asked for by the caller makes up for a background, the glyph has none: at .7 it is anything
        strict = max(self.similarity if similarity is None else similarity, self.similarity)
        glyph = self.match_template_glyph(image, similarity=strict, search=search)
        return glyph if glyph or glyph.similarity > luma.similarity else luma

    def match(self, image, similarity=None, colordiff=None, search=None) -> MatchResult:
        method = self.method
        if method == 'match_color':
            return self.match_color(image, colordiff=colordiff)
        if method == 'match_template':
            return self.match_template(image, similarity=similarity, search=search, luma=False)
        if method == 'match_template_luma':
            return self.match_template(image, similarity=similarity, search=search, luma=True)
        if method == 'match_template_white':
            return self.match_template_white(image, similarity=similarity, search=search)
        if method == 'match_template_glyph':
            return self.match_template_glyph(image, similarity=similarity, search=search)
        if method == 'match_template_luma_glyph':
            return self.match_template_luma_glyph(image, similarity=similarity, search=search)
        colordiff = self.colordiff if colordiff is None else colordiff
        if method == 'match_template_color':
            return self.match_template(image, similarity=similarity, search=search, luma=False,
                                       colordiff=colordiff)
        return self.match_template(image, similarity=similarity, search=search, luma=True,
                                   colordiff=colordiff)

    def match_multi(self, image, similarity=None, search=None, threshold=3) -> "list[MatchResult]":
        """
        Find every place the template appears, e.g. the same button on each row of a list

        Args:
            image:
            similarity (float):
            search: See _search_area(), usually 'full' or an area
            threshold (int): Matches closer than this in pixels are merged

        Returns:
            list[MatchResult]: Sorted from top to bottom, left to right
        """
        similarity = self.similarity if similarity is None else similarity
        search = self._search_area(image, search)
        cropped = rgb2luma(crop(image, search, copy=False))
        template = self.image_luma
        height, width = cropped.shape[:2]
        t_height, t_width = template.shape[:2]
        if width < t_width or height < t_height:
            return []

        res = cv2.matchTemplate(template, cropped, cv2.TM_CCOEFF_NORMED)
        ys, xs = np.where(res > similarity)
        points = sorted(zip(ys.tolist(), xs.tolist()))
        # merge near points, keep the best of each group
        groups = []
        for y, x in points:
            for group in groups:
                gy, gx = group[0]
                if abs(gy - y) <= max(threshold, t_height // 2) and abs(gx - x) <= max(threshold, t_width // 2):
                    group.append((y, x))
                    break
            else:
                groups.append([(y, x)])
        results = []
        for group in groups:
            y, x = max(group, key=lambda p: res[p[0], p[1]])
            move = Point((x, y)) + search.upperleft - self.area.upperleft
            results.append(MatchResult(
                match=True, area=self.area.move(move), move=move, button=self.button.move(move),
                similarity=float(res[y, x])))
        results.sort(key=lambda r: (r.area[1], r.area[0]))
        return results


# An asset declares by the name of a method of Template how it is matched. Alasio has none for the glyphs
Template.match_template_white = TemplateState.match_template_white
Template.match_template_glyph = TemplateState.match_template_glyph
Template.match_template_luma_glyph = TemplateState.match_template_luma_glyph


class Button:
    """
    The runtime state of an asset: its templates and where it matched last time.
    A Button is what gets clicked: `device.click()` reads `.button` and logs `str()`.
    """

    def __init__(self, asset: Asset):
        self.asset = asset
        self.name = asset.name
        func = asset._template_lambda
        templates = func if type(func) is tuple else func()
        langs = asset_lang()
        self.templates = [TemplateState(asset, t) for t in templates if t.lang in langs]
        # An asset of one server only (a dialog the other server was not seen to show, LOGIN_DOWNLOAD_FAILED is JP)
        # never matches on the other server, quietly
        if not self.templates and not templates:
            logger.warning(f'Asset {asset} has no template')
        self.interval = asset.interval
        self._result = None

    def __str__(self):
        return self.name

    __repr__ = __str__

    def __eq__(self, other):
        return str(self) == str(other)

    def __hash__(self):
        return hash(self.name)

    def __bool__(self):
        return True

    @property
    def area(self) -> Area:
        """
        The area of the last match, or of the first template if never matched
        """
        if self._result is not None:
            return self._result.area
        return self.templates[0].area

    @property
    def button(self) -> Area:
        """
        The click area of the last match, or of the first template if never matched
        """
        if self._result is not None:
            return self._result.button
        return self.templates[0].button

    @property
    def search(self) -> Area:
        return self.templates[0].search

    @property
    def result(self) -> "MatchResult | None":
        return self._result

    def clear_offset(self):
        self._result = None

    def match(self, image, similarity=None, colordiff=None, search=None) -> MatchResult:
        result = MatchResult(match=False, area=self.templates[0].area) if self.templates else None
        for template in self.templates:
            result = template.match(image, similarity=similarity, colordiff=colordiff, search=search)
            if result:
                self._result = result
                return result
        return result

    def match_color(self, image, colordiff=None) -> MatchResult:
        result = None
        for template in self.templates:
            result = template.match_color(image, colordiff=colordiff)
            if result:
                self._result = result
                return result
        return result

    def match_template(self, image, similarity=None, search=None) -> MatchResult:
        """
        Template only, ignore the color. For a button whose color changes (enabled / disabled / highlighted)
        """
        result = None
        for template in self.templates:
            result = template.match_template(image, similarity=similarity, search=search)
            if result:
                self._result = result
                return result
        return result

    def match_template_white(self, image, similarity=None, search=None, threshold=215) -> MatchResult:
        """
        Shape of the white glyph only, whatever is behind it. See TemplateState.match_template_white()
        """
        result = None
        for template in self.templates:
            result = template.match_template_white(image, similarity=similarity, search=search, threshold=threshold)
            if result:
                self._result = result
                return result
        return result

    def match_template_glyph(self, image, similarity=None, search=None) -> MatchResult:
        """
        The light glyph only, on any background. See TemplateState.match_template_glyph()
        """
        result = None
        for template in self.templates:
            result = template.match_template_glyph(image, similarity=similarity, search=search)
            if result:
                self._result = result
                return result
        return result

    def match_multi(self, image, similarity=None, search='full') -> "list[ClickButton]":
        out = []
        for template in self.templates:
            for result in template.match_multi(image, similarity=similarity, search=search):
                out.append(ClickButton(result.button, name=self.name, area=result.area))
        out.sort(key=lambda b: (b.area[1], b.area[0]))
        return out

    def release(self):
        for template in self.templates:
            template.release()


class ClickButton:
    """
    A plain area to click: a fixed coordinate, a row of a list, an OCR result
    """

    def __init__(self, button, name='CLICK_BUTTON', area=None):
        self.button = to_area(button)
        self.area = to_area(area) if area is not None else self.button
        self.name = name

    def __str__(self):
        return self.name

    __repr__ = __str__

    def __eq__(self, other):
        return str(self) == str(other)

    def __hash__(self):
        return hash(self.name)

    def __bool__(self):
        return True


_BUTTONS = {}


def get_button(obj) -> "Button | ClickButton":
    """
    Get the runtime Button of an asset. Buttons and ClickButtons pass through,
    so every helper accepts an asset, a Button or a ClickButton.

    Args:
        obj (Asset | Button | ClickButton):
    """
    if isinstance(obj, (Button, ClickButton)):
        return obj
    if isinstance(obj, Asset):
        key = f'{obj.path}/{obj.name}'
        try:
            return _BUTTONS[key]
        except KeyError:
            button = Button(obj)
            _BUTTONS[key] = button
            return button
    if isinstance(obj, (tuple, list)) and len(obj) == 4:
        return ClickButton(obj)
    raise TypeError(f'Not an asset or a button: {obj!r}')


def release_buttons():
    """
    Release the template images, they are reloaded on next use
    """
    for button in _BUTTONS.values():
        button.release()


@on_lang_change
def _drop_buttons(lang):
    """
    A Button built before the language changed holds the templates of the previous language
    """
    release_buttons()
    _BUTTONS.clear()
