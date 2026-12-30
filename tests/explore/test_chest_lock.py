"""T17 神圣宝箱: the lock is picked on a page that behaves by the game's data"""
import random
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from assets.explore.lock.asset import LOCK_CHECK, LOCK_CLOSE, LOCK_KEY
from module.base.button import get_button
from tasks.explore.minigames import chest_lock as lock
from tasks.explore.minigames import runner
from tasks.explore.minigames.data import _all_specs_index, minigame_spec
from tasks.map.world.world import DONE, FAILED, SKIP

BLUE, DARK = (216, 230, 245), (156, 157, 157)
# Size of the button from the first touch on
SMALL = .86


class Game:
    """
    The page as 20098 showed it, drawn with the templates.

    Args:
        delay: Seconds from a touch to the game, and from the game to its picture, together
        age: Seconds of them that a picture is old
        strict: If one miss closes the page and the seal has to be touched again
        after: Units a second the key runs after a hit
        look: Seconds between two pictures
        fade: Seconds the page comes with an empty bar and a key at rest
        flash: Seconds the whole bar is lit after a miss
        veil: Seconds the key is not seen after a hit
        pause: Seconds the key stands still after a hit
        loot: Seconds from the end of the page to 获得, None for a chest that does not open by itself
    """

    def __init__(self, pid, monkeypatch, delay=.15, age=.06, strict=False, after=None, look=.18, seed=0, stuck=False,
                 fade=.5, flash=0., veil=.3, pause=.8, loot=None):
        self.loot, self.taken, self.gone = loot, False, 0.
        self.speed, self.zones = lock.LOCKS[pid]
        self.delay, self.age, self.strict, self.after, self.look_ = delay, age, strict, after, look
        self.random, self.stuck = random.Random(seed), stuck
        self.fade, self.flash, self.veil, self.lit, self.veiled = fade, flash, veil, 0., 0.
        self.pause, self.pressed = pause, False
        self.now, self.shown, self.unlocked, self.opened = 1000., False, False, 0
        self.presses, self.sent, self.touches, self.clicks = 0, 0, [], []
        monkeypatch.setattr(lock.time, 'time', lambda: self.now)
        monkeypatch.setattr(lock, 'Timer', lambda limit, count=0: SimpleNamespace(limit=limit))
        monkeypatch.setattr(runner, 'find_safe_interact_row',
                            lambda image, keywords: ('调查', 'ROW') if not self.unlocked else None)
        self.device = SimpleNamespace(image=None, frame_time=None, click=self.click, stuck_record_clear=lambda: None,
                                      screenshot_interval_set=lambda *a: None)
        self.joystick = SimpleNamespace(tap=self.tap)
        self.open()

    def open(self):
        self.pressed = False
        self.shown, self.met, self.opened, self.keyed = True, set(), self.opened + 1, (self.now + self.fade, .25)

    def click(self, button):
        self.clicks.append(str(button))
        assert button == 'ROW' and not self.shown
        self.open()

    def tap(self, point, delay_ms=0):
        # On the smaller button too
        x1, y1, x2, y2 = LOCK_CHECK.button
        assert np.hypot(point[0] - (x1 + x2) / 2., point[1] - (y1 + y2) / 2.) < SMALL * (x2 - x1) / 2. - 10.
        assert self.shown and delay_ms >= 0
        self.sent += 1
        self.touches.append(self.now + delay_ms / 1000. + self.delay - self.age + self.random.gauss(0, .01))

    def place(self, when):
        """Units upwards from the middle, at a time of the game"""
        begun, at = self.keyed
        return lock.LINE / 2. * float(lock.wave(at + max(when - begun, 0.) / self.period))

    @property
    def period(self):
        # 20098 12-29: a little longer than by the speed of the data
        return 2. * lock.LINE / self.speed + .031

    def press(self, when):
        self.presses, self.pressed = self.presses + 1, True
        place = self.place(when)
        hit = {z for z in self.zones if abs(z[0] - place) <= z[1] / 2.} - self.met
        self.met |= hit
        self.lit, self.veiled = (self.lit, when + self.veil) if hit else (when + self.flash, self.veiled)
        if hit:
            at = self.keyed[1] + max(when - self.keyed[0], 0.) / self.period
            self.keyed, self.speed = (when + self.pause, at), self.after or self.speed
        if len(self.met) == len(self.zones):
            self.unlocked, self.shown, self.gone = True, False, self.now
        elif not hit and self.strict:
            self.shown = False

    def screenshot(self):
        self.now += self.look_ * self.random.uniform(.7, 1.5)
        for touch in [t for t in self.touches if t <= self.now]:
            self.touches.remove(touch)
            if self.shown and not self.stuck:
                self.press(touch)
        # Taken a moment ago, and what it shows is older by the way to here
        taken = self.now - .02
        self.device.frame_time = taken + self.random.gauss(0, .01)
        self.device.image = np.zeros((720, 1280, 3), np.uint8)
        if self.shown:
            self.device.image = self.draw(taken - self.age)

    def draw(self, when):
        image = np.full((720, 1280, 3), 190, np.uint8)
        image[113:605, 932:955] = DARK
        for zone in self.zones if when >= self.keyed[0] or self.met else ():
            top, bottom = (round(lock.MIDDLE - (zone[0] + side * zone[1] / 2.) * lock.UNIT) for side in (1, -1))
            image[top:bottom, 936:952] = DARK if zone in self.met else BLUE
        if when < self.lit:
            image[113:605, 932:955] = 255, 120, 120
        for button in LOCK_CHECK, LOCK_CLOSE:
            x1, y1, x2, y2 = get_button(button).templates[0].area
            drawn = get_button(button).templates[0].image
            if button is LOCK_CHECK and self.pressed:
                # 20098 12-29: smaller from the first touch on, until the page is left
                drawn = cv2.resize(drawn, None, fx=SMALL, fy=SMALL, interpolation=cv2.INTER_AREA)
                x1, y1 = (x1 + x2 - drawn.shape[1]) // 2, (y1 + y2 - drawn.shape[0]) // 2
            image[y1:y1 + drawn.shape[0], x1:x1 + drawn.shape[1]] = drawn
        if when < self.veiled:
            return image
        ring = get_button(LOCK_KEY).templates[0].image
        top = round(lock.MIDDLE - self.place(when) * lock.UNIT) - lock.SHAFT
        image[top:top + ring.shape[0], 866:866 + ring.shape[1]] = ring
        image[top + lock.SHAFT - 5:top + lock.SHAFT + 6, 928:985] = 240
        return image

    def loop(self, skip_first=True, timeout=None):
        end = self.now + getattr(timeout, 'limit', timeout)
        if skip_first and self.device.image is not None:
            yield
        while self.now < end:
            self.screenshot()
            yield

    def is_loot(self):
        return self.unlocked and self.loot is not None and not self.taken and self.now >= self.gone + self.loot

    def appear(self, button):
        if button is lock.GET_REWARD:
            return self.is_loot()
        if button not in (LOCK_CHECK, LOCK_CLOSE):
            return False
        return bool(get_button(button).match(self.device.image))

    def appear_then_click(self, button, interval=0):
        if self.appear(button):
            self.clicks.append(str(button))
            self.shown, self.taken = False, button is lock.GET_REWARD
            return True
        return False

    def is_in_main(self):
        return not self.shown and not self.is_loot()

    def field_special_kibo(self):
        return None


def test_every_sealed_chest_has_its_lock():
    sealed = {pid for pid, spec in _all_specs_index()[1].items() if spec.type == 17}
    assert sealed == set(lock.LOCKS) and len(sealed) == 12
    for _, zones in lock.LOCKS.values():
        ends = sorted((place - size / 2., place + size / 2.) for place, size in zones)
        assert all(a[1] <= b[0] + 20. for a, b in zip(ends, ends[1:]))
        assert ends[0][0] >= -lock.LINE / 2. and ends[-1][1] <= lock.LINE / 2.


@pytest.mark.parametrize('pid', sorted(lock.LOCKS))
@pytest.mark.parametrize('kwargs', [
    dict(), dict(strict=True), dict(delay=.2, strict=True), dict(delay=.08), dict(after=180), dict(after=1000),
    dict(look=.35, delay=.25), dict(flash=.9, veil=.8), dict(flash=.9, delay=.2, strict=True), dict(fade=1.5)])
def test_the_lock_opens(monkeypatch, pid, kwargs):
    game = Game(pid, monkeypatch, seed=pid, **kwargs)
    game.screenshot()
    assert lock.pick_lock(game, minigame_spec(pid)) == DONE
    # The X only after a miss, and then the seal again
    assert game.unlocked and game.clicks.count('ROW') == game.opened - 1 >= game.clicks.count(str(LOCK_CLOSE))


@pytest.mark.parametrize('delay', [.05, .13, .2])
def test_the_first_hit_tells_the_delay(monkeypatch, delay):
    """The widest zone comes first and may be met beside its middle, the narrow ones need the real delay"""
    game, lates = Game(20098, monkeypatch, delay=delay), []
    judge = lock.Lock._judge
    monkeypatch.setattr(lock.Lock, '_judge', lambda self, *a: (judge(self, *a), lates.append(self.late)))
    game.screenshot()
    assert lock.pick_lock(game, minigame_spec(20098)) == DONE
    assert game.presses == 3 and lates[0] == pytest.approx(delay, abs=.035)


def test_where_the_key_stood_after_the_hit_on_20098():
    """Film of 12-29: planned for row 520 on the way down with .12 s, the key stood 14 rows above it"""
    picked, zone = lock.Lock(None, 20098, .12), (-242, 208)
    picked.touch, picked.presses = (1000., zone, False), 1
    picked.stood = [(-.13, 454.), (.07, None), (.19, None), (.38, 506.), (.57, 510.), (.67, 512.), (.8, 514.)]
    picked._judge({zone}, {zone: None}, True)
    assert picked.met == {zone} and picked.late == pytest.approx(.091, abs=.002)
    # Before the touch it had turned at the end of the bar: the same row on the way down and up
    picked.late, picked.touch, picked.stood = .12, (1000., zone, False), [(-.25, 570.), (-.1, 570.), *picked.stood]
    picked._judge({zone}, {zone: None}, True)
    assert picked.late == pytest.approx(.091, abs=.002)


def test_an_effect_on_the_bar_is_no_hit(monkeypatch):
    game = Game(20098, monkeypatch, flash=1.5, delay=.6)
    game.screenshot()
    seen = []
    judge = lock.Lock._judge

    def judged(self, new, colours, sure):
        judge(self, new, colours, sure)
        seen.append(self.met <= game.met)

    monkeypatch.setattr(lock.Lock, '_judge', judged)
    lock.pick_lock(game, minigame_spec(20098))
    assert seen and all(seen)


@pytest.mark.parametrize('loot', [0., .3, 1.7, 3.5])
@pytest.mark.parametrize('look', [.1, .35])
def test_the_chest_opens_with_the_lock(monkeypatch, loot, look):
    """20098 12-30: 1.7 s after the page 获得 came, taken for an unknown page"""
    game = Game(20098, monkeypatch, loot=loot, look=look)
    game.screenshot()
    assert lock.pick_lock(game, minigame_spec(20098)) == lock.LOOT
    # With few pictures a second the first try may miss, the page is closed once in any case
    assert game.clicks[-1] == str(lock.GET_REWARD) and game.clicks.count(str(lock.GET_REWARD)) == 1
    assert game.is_in_main()


def test_an_unknown_page_is_not_taken_for_an_open_lock(monkeypatch):
    game = Game(20098, monkeypatch)
    game.screenshot()
    game.is_in_main = lambda: False
    assert lock.pick_lock(game, minigame_spec(20098)) == FAILED


def test_a_lock_that_never_answers_is_left_by_the_x(monkeypatch):
    game = Game(20098, monkeypatch, stuck=True)
    game.screenshot()
    assert lock.pick_lock(game, minigame_spec(20098)) == FAILED
    # A press without an effect ends the try: the X, and the seal once more with another delay
    assert game.clicks == [str(LOCK_CLOSE), 'ROW'] * (lock.OPENED - 1) + [str(LOCK_CLOSE)] and not game.shown


def test_the_page_after_a_touch_is_still_the_page(monkeypatch):
    """20098 12-29: a zone was met by the first press, the smaller button was taken for a page that is gone"""
    game = Game(20098, monkeypatch)
    game.screenshot()
    game.press(game.now + 1.)
    game.now += 3.
    game.screenshot()
    assert not game.appear(LOCK_CHECK) and lock.is_lock_open(game)
    assert lock.leave_lock(game) and game.clicks == [str(LOCK_CLOSE)]


@pytest.mark.parametrize('name', ['kibo/release_empty_slots', 'kibo/jp_release_mode', 'event/delivery_open'])
def test_the_x_of_another_page_is_not_touched(monkeypatch, name):
    game = Game(20098, monkeypatch)
    image = cv2.cvtColor(cv2.imread(f'collection/{name}.webp'), cv2.COLOR_BGR2RGB)
    game.is_in_main, game.draw = lambda: False, lambda when: image
    game.screenshot()
    assert game.appear(LOCK_CLOSE) and not lock.is_lock_open(game)
    assert not lock.leave_lock(game) and not game.clicks


def test_a_miss_ends_the_try_and_is_no_open_lock(monkeypatch):
    game = Game(20098, monkeypatch, stuck=True)
    game.screenshot()
    monkeypatch.setattr(lock, '_row_again', lambda ui: None)
    assert lock.pick_lock(game, minigame_spec(20098)) == FAILED
    assert game.sent == 1 and game.clicks == [str(LOCK_CLOSE)]


@pytest.mark.parametrize('presses, result', [(0, lock.FAILED), (1, lock.LOOT)])
def test_a_reward_without_a_press_is_not_this_chest(monkeypatch, presses, result):
    closed = []
    monkeypatch.setattr(lock, '_play', lambda ui, pid, late: SimpleNamespace(presses=presses, late=late))
    monkeypatch.setattr(lock, '_row_again', lambda ui: lock.LOOT)
    monkeypatch.setattr(lock, '_take_loot', closed.append)
    assert lock.pick_lock('ui', minigame_spec(20098)) == result and closed == ['ui']


def test_no_dialog_is_touched(monkeypatch):
    game = Game(20098, monkeypatch)
    game.screenshot()
    game.appear = lambda button: button in (lock.POPUP_CONFIRM, LOCK_CLOSE)
    assert not lock.leave_lock(game) and not game.clicks


def test_a_lock_without_data_is_left(monkeypatch):
    game = Game(20098, monkeypatch)
    game.screenshot()
    assert lock.pick_lock(game, SimpleNamespace(id=1)) == SKIP
    assert not game.presses and not game.shown


def test_the_page_of_20098():
    image = cv2.cvtColor(cv2.imread('collection/explore/chest_lock/low.webp'), cv2.COLOR_BGR2RGB)
    assert lock.key_row(image) == pytest.approx(582., abs=2.)
    assert get_button(LOCK_CHECK).match(image) and get_button(LOCK_CLOSE).match(image)
    for zone in lock.LOCKS[20098][1]:
        top, bottom = (round(v) for v in lock.zone_rows(zone))
        # The key runs over the lowest one
        assert np.median(image[top:bottom, 940:947]) > 200
        assert (lock.zone_colour(image, zone, 582.) > 200).all()
        assert image[top - 12:top - 8, 940:947].max() < 180


def test_the_page_while_it_comes():
    """20098 12-28: the padlock is up, the bar has no zones yet and the key stands still. Nothing is taken from that"""
    first = cv2.cvtColor(cv2.imread('collection/explore/chest_lock/fade.webp'), cv2.COLOR_BGR2RGB)
    page = cv2.cvtColor(cv2.imread('collection/explore/chest_lock/low.webp'), cv2.COLOR_BGR2RGB)
    assert get_button(LOCK_CHECK).match(first) and lock.key_row(first) == pytest.approx(355., abs=2.)
    opened = lock.Lock(None, 20098, .12)
    for n in range(3):
        opened.look(first, 1000. + .1 * n)
    assert opened.fresh is None and not opened.key.seen
    opened.look(page, 1001.)
    opened.look(page, 1001.2)
    assert np.abs(opened.fresh - (215, 230, 245)).max() < 4 and len(opened.key.seen) == 1


def test_the_page_after_a_hit(monkeypatch):
    """20098 12-29: the lower zone was met. It is empty then, the button is smaller, and it is still the page"""
    game = Game(20098, monkeypatch)
    page, light, met = (cv2.cvtColor(cv2.imread(f'collection/explore/chest_lock/{n}.webp'), cv2.COLOR_BGR2RGB)
                        for n in ('low', 'light', 'met'))
    for image, is_page in ((page, True), (light, False), (met, True)):
        # The light of the hit hides the key for a moment, that alone is no reason to leave
        game.device.image = image
        assert lock.is_lock_open(game) == is_page and game.appear(LOCK_CLOSE)
    assert not game.appear(LOCK_CHECK)
    picked, zones = lock.Lock(None, 20098, .12), lock.LOCKS[20098][1]
    picked.look(page, 1000.)
    picked.look(page, 1000.2)
    picked.touch, picked.presses = (1001., zones[0], False), 1
    picked.look(light, 1001.1)
    picked.look(met, 1002.)
    picked.look(met, 1002.2)
    assert picked.met == {zones[0]} and not picked.missed and picked.touch is None
