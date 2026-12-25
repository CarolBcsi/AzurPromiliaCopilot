"""The looks of a walk as the proof that no special kibo is near (SpecialWatch.is_special_seen_clear)"""
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.kibo import special
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.marker import SpecialMarker
from tasks.kibo.special import SpecialWatch

PLANE, CAMP = 101000, (660.8, 938.5)


class _Walk(SpecialWatch):
    def __init__(self, monkeypatch):
        self.now, self.riding, self.fight, self.markers = 1000., True, False, []
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), frame_time=None)
        self.minimap = SimpleNamespace(plane=PLANE, position=None, position_time=0., result=None)
        self.map_camera = None
        self.is_in_main = lambda: True
        self.is_special_hidden = lambda: self.fight
        monkeypatch.setattr(special.time, 'time', lambda: self.now)
        monkeypatch.setattr(special, 'is_riding', lambda image: self.riding)
        monkeypatch.setattr(special, 'special_markers', lambda image: self.markers)
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: None)
        self.plain = True
        monkeypatch.setattr(special, 'is_minimap_plain', lambda image: self.plain)
        monkeypatch.setattr(special, 'game_lang', lambda: 'cn')
        monkeypatch.setattr(special, 'LOOK_CLIENTS', ('cn',))
        self._special_seen_once = lambda: None

    def look(self, x, z, seconds=1., read=0., new=True):
        self.now += seconds
        if new:
            self.device.image = np.full((720, 1280, 3), int(self.now * 10) % 251, np.uint8)
        self.minimap.position, self.minimap.position_time = (x, z), self.now - read
        return self.special_look()

    def way(self, metres, step=10., **kwargs):
        """A straight way to the camp from the east"""
        while metres > 0:
            self.look(CAMP[0] + metres, CAMP[1], **kwargs)
            metres -= step
        self.riding = False
        self.look(*CAMP)


@pytest.mark.parametrize('metres', [98., 60.])
def test_the_way_to_a_camp_shows_that_nothing_special_is_there(monkeypatch, metres):
    walk = _Walk(monkeypatch)
    walk.way(metres)
    assert walk.is_special_seen_clear()
    # The oldest look it needs, not this one: the last ones were too near for the marker
    assert special.COVER_SECONDS <= walk.now - walk.special_seen_since() < 10.
    # Not where she did not look, and not for ever
    walk.minimap.position = CAMP[0] - 40., CAMP[1]
    assert not walk.is_special_seen_clear()
    walk.minimap.position = CAMP
    walk.now += special.CLEAR_SECONDS
    assert not walk.is_special_seen_clear()


@pytest.mark.parametrize('change', [
    # On foot nothing shows in a fight that is out of the picture
    dict(riding=False),
    # Something on the minimap may be the figure under the yellow ring
    dict(plain=False),
    # A short way leaves the places next to her: under 12 m the marker is out
    dict(metres=20.),
    # Every look at the same place, or two pictures of one moment
    dict(step=2., seconds=.1, metres=20.),
    # A picture that stands still is one look, however long it is looked at, and three of one second are one moment
    dict(new=False), dict(seconds=.6),
    # Her place was read too long ago, or she flew on for .8 s since: nothing nearer than 24 m counts
    dict(read=3.), dict(read=.8, metres=60.)])
def test_too_little_was_seen(monkeypatch, change):
    walk = _Walk(monkeypatch)
    walk.riding, walk.plain = change.pop('riding', True), change.pop('plain', True)
    walk.way(change.pop('metres', 98.), **change)
    assert not walk.is_special_seen_clear()


def test_a_marker_on_one_look_ends_the_proof(monkeypatch):
    """12-25 00:10: the marker of a 星彩黑白无安 of the camp showed on one look, 15 m before she landed there"""
    walk = _Walk(monkeypatch)
    walk.way(98.)
    assert walk.is_special_seen_clear()
    walk.markers = [SpecialMarker((318, 447), 20)]
    walk.look(*CAMP)
    walk.markers, walk.riding = [], True
    walk.way(98.)
    assert not walk.is_special_seen_clear()
    # Not before it could have come back into sight
    walk.now += special.CLEAR_SECONDS
    walk.riding = True
    walk.way(98.)
    assert walk.is_special_seen_clear()


def test_the_time_of_the_picture_counts(monkeypatch):
    """A stream that stood still shows what it missed in one go"""
    walk = _Walk(monkeypatch)
    monkeypatch.setattr(SpecialWatch, '_special_look_keep', _kept_at(walk, 500.))
    walk.way(98.)
    assert not walk.is_special_seen_clear()


def _kept_at(walk, shown, keep=SpecialWatch._special_look_keep):
    def keep_at(self, now):
        self.device.frame_time = shown + (now - 1000.) / 50
        keep(self, now)
    return keep_at


def test_a_fight_hides_the_marker(monkeypatch):
    walk = _Walk(monkeypatch)
    walk.fight = True
    walk.way(98.)
    assert not walk._special_looks and not walk.is_special_seen_clear()
    walk.fight = False
    # It is back some seconds after the fight
    walk.look(*CAMP, seconds=special.FIGHT_HIDES - 1)
    assert not walk._special_looks
    walk = _Walk(monkeypatch)
    walk.way(98.)
    walk._special_fight_at = walk.now
    assert not walk.is_special_seen_clear()


def test_nothing_is_proven_where_a_rare_kibo_may_stand(monkeypatch):
    walk = _Walk(monkeypatch)
    walk.way(98.)
    x, _, z = RARE_SPOTS[PLANE][3][0]
    walk._special_looks = [(at, plane, (x + place[0] - CAMP[0], z + place[1] - CAMP[1]), off)
                           for at, plane, place, off in walk._special_looks]
    walk.minimap.position = x, z
    assert not walk.is_special_seen_clear()
    monkeypatch.setattr(special, 'RARE_SPOTS', {})
    assert walk.is_special_seen_clear()


def test_a_task_without_the_watch_proves_nothing(monkeypatch):
    walk = _Walk(monkeypatch)
    walk.way(98.)
    with walk.special_watch_off():
        assert not walk.is_special_seen_clear()
    assert walk.is_special_seen_clear()


def test_no_proof_on_a_client_whose_marker_was_never_seen(monkeypatch):
    walk = _Walk(monkeypatch)
    walk.way(98.)
    monkeypatch.setattr(special, 'game_lang', lambda: 'jp')
    assert not walk.is_special_seen_clear()


@pytest.mark.parametrize('lang', ['cn', 'jp'])
def test_no_way_here_proves_anything_as_shipped(monkeypatch, lang):
    """12-25 13:24: flown to within 35 m of a special kibo without its marker, it came up when she got on again"""
    shipped = special.LOOK_CLIENTS
    walk = _Walk(monkeypatch)
    monkeypatch.setattr(special, 'LOOK_CLIENTS', shipped)
    monkeypatch.setattr(special, 'game_lang', lambda: lang)
    walk.way(98.)
    assert walk._special_looks and not walk.is_special_seen_clear()
