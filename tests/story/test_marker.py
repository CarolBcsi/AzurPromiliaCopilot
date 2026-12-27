import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.story import story
from tasks.story.marker import (
    DistanceCheck, MarkerIcon, QuestMarker, _markers_at, blue_blobs, quest_marker, quest_markers)
from tasks.story.story import StoryQuest


class TestMarker:
    @image('story/marker_ahead.webp')
    def test_ahead(self, main: StoryQuest):
        # 寻找可疑的营地 784 m away, a little left of the centre
        marker = quest_marker(main.device.image)
        assert marker.distance == 784
        assert marker.point == pytest.approx((445, 321), abs=4)
        assert marker.side == ''
        # 17.4 degrees: 195 px at the focal length of the camera
        assert -19 < marker.bearing < -15

    @image('story/marker_right.webp')
    def test_out_of_view(self, main: StoryQuest):
        # The target out of view on the right: the star held at the right edge with a chevron, 687 m
        marker = quest_marker(main.device.image)
        assert marker.distance == 687
        assert marker.held
        assert marker.side == 'right'
        assert marker.bearing == pytest.approx(90, abs=8)

    @image('story/marker_low.webp')
    def test_held_behind_right(self, main: StoryQuest):
        # Low on the right next to the skill cluster with a chevron, 809 m: held on the ellipse, right and behind
        marker = quest_marker(main.device.image)
        assert marker.distance == 809
        assert marker.held
        assert marker.side == 'right'
        assert 105 < marker.bearing < 130

    @image('story/jp_marker_buttons.webp')
    def test_held_between_the_skill_buttons(self, main: StoryQuest):
        # Following an NPC (JP live 12-27), .7 s after a look that found no marker
        marker = quest_marker(main.device.image, 2)
        assert (marker.distance, marker.side) == (8, 'right')

    @image('combat/hud_auto_off.webp')
    def test_blue_without_glow(self, main: StoryQuest):
        # Before the blue of a far hill its glow is no blob of its own, the white leaves are found
        assert not _markers_at(main.device.image, MarkerIcon.of(2), blue_blobs(main.device.image))
        marker = quest_marker(main.device.image, 2)
        assert (marker.distance, marker.side, marker.found) == (15, '', 'leaves')
        assert marker.point == pytest.approx((657, 220), abs=3)

    @image('kibo_skill/stage_kibo_ready.webp')
    def test_blue_between_clouds(self, main: StoryQuest):
        assert quest_marker(main.device.image, 2).distance == 13

    @image('story/marker_ahead.webp')
    def test_no_blue_marker(self, main: StoryQuest):
        assert quest_marker(main.device.image, 2) is None

    @image('story/marker_four.webp')
    def test_four_targets(self, main: StoryQuest):
        # 在客厅中四处走走 0/4 inside 弗利斯领主家 (live 12-04): a star per target, the nearest is walked to first
        assert sorted(m.distance for m in quest_markers(main.device.image)) == [14, 25, 40, 45]
        assert quest_marker(main.device.image).distance == 14

    @image('base/world_night.webp')
    def test_journey_marker(self, main: StoryQuest):
        # The gold marker of a 旅途 quest (战胜铁鬃霸主, 195m) is not the main story's star
        assert quest_marker(main.device.image) is None

    @image('base/world_day.webp')
    def test_none(self, main: StoryQuest):
        assert quest_marker(main.device.image) is None

    @image('story/dialogue.webp')
    def test_dialogue(self, main: StoryQuest):
        assert quest_marker(main.device.image) is None

    @image('story/marker_near.webp')
    def test_near_over_tracker(self, main: StoryQuest):
        # 带驮驮龙回去 at night, 10 m: drawn over the quest tracker's text, its glow broken into pieces (live 12-04)
        marker = quest_marker(main.device.image)
        assert marker.distance == 10
        assert marker.point == pytest.approx((273, 294), abs=4)
        assert marker.side == '', 'on screen, not held at an edge'
        # 10 m off, she stands before the camera: 30 degrees for the camera, 45 for her
        assert -48 < marker.bearing < -42


def test_held_ellipse():
    # Stars of the live walk of 12-04 that took the distance from 86 m to 122 m: held low in the middle, behind
    for point, bearing in (((800, 542), 157), ((725, 556), 168), ((669, 560), 176)):
        marker = QuestMarker(point=point, distance=100)
        assert marker.held, point
        assert marker.bearing == pytest.approx(bearing, abs=4), point
    # On the view: ahead, up a slope, near on the ground ahead
    assert not QuestMarker(point=(445, 321), distance=784).held
    assert not QuestMarker(point=(404, 148), distance=300).held
    assert not QuestMarker(point=(700, 550), distance=3).held
    # Held at the top, three views of 12-04 from one place at a target 95 right, 55 left and 20 degrees right of them
    for point, bearing in (((957, 175.5), 50), ((369, 149.5), -41), ((753.5, 102), 16)):
        marker = QuestMarker(point=point, distance=270)
        assert marker.held, point
        assert marker.bearing == pytest.approx(bearing, abs=3), point
    # 10 m behind, held low in the middle inside 弗利斯领主家 (live 12-04): behind, not ahead
    behind = QuestMarker(point=(566, 556), distance=10)
    assert behind.held and abs(behind.bearing) > 150
    # Near at a side edge while following an NPC (live 12-04): held, the bearing is its side
    near = QuestMarker(point=(1054, 314), distance=5)
    assert near.held and near.side == 'right' and near.bearing == pytest.approx(90, abs=5)
    assert QuestMarker(point=(445, 321), distance=784).bearing == pytest.approx(-17.4, abs=2)


class TestMinimapStar:
    @image('story/manor_hall.webp')
    def test_in_reach(self, main: StoryQuest):
        # Inside 弗利斯领主家 the target 17 m off: its star within the minimap's rim, in its yellow glow
        from tasks.story.marker import minimap_stars
        stars = minimap_stars(main.device.image)
        assert len(stars) == 1
        assert stars[0].point == pytest.approx((101, 101), abs=2)
        assert not stars[0].held

    @image('story/tracker_bright.webp')
    def test_held(self, main: StoryQuest):
        # 60 m off in 弗利斯城: held at the rim, its direction only
        from tasks.story.marker import minimap_stars
        stars = minimap_stars(main.device.image)
        assert [s.held for s in stars] == [True]
        assert stars[0].point == pytest.approx((175, 81), abs=2)

    @image('story/marker_four.webp')
    def test_several(self, main: StoryQuest):
        from tasks.story.marker import minimap_stars
        assert len(minimap_stars(main.device.image)) >= 2

    @image('base/world_day.webp')
    def test_world(self, main: StoryQuest):
        # Whatever the minimap shows here, no star at its centre (the player's arrow)
        from tasks.map.resource.const import MINIMAP_CENTER
        from tasks.story.marker import minimap_stars
        for star in minimap_stars(main.device.image):
            assert math.dist(star.point, MINIMAP_CENTER) >= 10


def test_star_world():
    # A star 12 px right of the player on a minimap of 1.206 px/m: 10 m east
    from tasks.map.minimap.minimap import MinimapTracker
    from tasks.story.marker import MinimapStar, star_world
    tracker = MinimapTracker()
    tracker.set_plane(101000, position=(200., 700.))
    tracker.position = (200., 700.)
    star = MinimapStar(point=(145, 114), similarity=1., held=False)
    x, z = star_world(tracker, star)
    assert math.dist((x, z), (200., 700.)) == pytest.approx(math.hypot(*star.offset) / tracker.map.px_per_m, abs=0.1)


class TestDistances:
    @pytest.mark.parametrize('read, believed', [
        # The first one, then those that fit it, a digit lost once
        ([176, 176, 172, 17, 165], [0, 176, 172, 0, 165]),
        # Three wrong ones in a row (JP live 12-27)
        ([176, 176, 76, 7, 17, 176], [0, 176, 0, 0, 0, 176]),
        # Teleported nearer: two that agree
        ([176, 176, 20, 18, 15], [0, 176, 0, 18, 15]),
        ([176, 176, 0, 170], [0, 176, 0, 170]),
        ([1, 1], [0, 1]),
    ])
    def test_believed(self, clock, read, believed):
        check, out = DistanceCheck(), []
        for distance in read:
            clock.sleep(1)
            out.append(check.believe(distance))
        assert out == believed


class TestMarkerWalk:
    """A walk to the marker, a look at the HUD takes a second"""
    AHEAD, OVER_TRACKER = (640, 300), (227, 296)

    @pytest.fixture
    def main(self, clock, monkeypatch):
        main = StoryQuest(Config('template'), device=SimpleNamespace(image=None))
        main.device.screenshot = lambda: clock.sleep(1)
        main.is_in_main, main.story_row = lambda: True, lambda state: None
        main.joystick, main.looks, main.places = MagicMock(), [], []
        main.world_goto = lambda plane, position, threshold: main.places.append(('grid', position)) or True
        main.story_target_goto = lambda state: main.places.append('big map')
        main.story_minimap_target = lambda plane, marker: None

        def look(image, kind):
            # The last one stays
            distance, point = main.looks.pop(0) if len(main.looks) > 1 else main.looks[0]
            return QuestMarker(point=point, distance=distance)

        monkeypatch.setattr(story, 'quest_marker', look)
        return main

    def test_arrives(self, main):
        main.looks = [(d, self.AHEAD) for d in (20, 13, 6, 1)]
        assert main.story_walk_marker(None) and not main.story_way_blocked

    def test_lost_digit_is_no_arrival(self, main):
        # 12 m, once read as 1
        main.looks = [(d, self.AHEAD) for d in (30, 30, 1, 30, 24, 18, 12, 6, 1, 1)]
        assert main.story_walk_marker(None)
        assert len(main.looks) == 1

    def test_over_the_tracker(self, main):
        # Its distance is read into the tracker's text there, the same wrong one twice: turned into the view first
        main.looks = [(1, self.OVER_TRACKER), (1, self.OVER_TRACKER), (176, self.AHEAD)]
        assert not main.story_walk_marker(None)
        assert main.joystick.camera_turn.call_count == 2 and main.story_way_blocked

    def test_blocked_way(self, main, clock):
        # A corner of 都市国家フリス, 171 m from the target
        main.looks = [(171, self.AHEAD)]
        start = clock.now
        assert not main.story_walk_marker(None)
        assert main.story_way_blocked and clock.now - start < 40
        assert main.joystick.jump.call_count == story.MARKER_STALLS

    def test_not_blocked_by_a_misread_best(self, main):
        # 7 for 176 is no distance the next ones have to beat
        main.looks = [(d, self.AHEAD) for d in (176, 176, 7, *range(170, 0, -6), 1, 1)]
        assert main.story_walk_marker(None)
        assert not main.joystick.jump.called

    @pytest.mark.parametrize('after, blocked', [(2, False), (171, True)])
    def test_blocked_way_by_the_big_map(self, main, after, blocked):
        main.looks = [(171, self.AHEAD)]

        def goto(state):
            main.places.append('big map')
            main.looks = [(after, self.AHEAD)]

        main.story_target_goto = goto
        main.story_marker_goto(None, 101000, QuestMarker(point=self.AHEAD, distance=171))
        assert main.places == ['big map'] and main.story_way_blocked is blocked

    def test_no_marker_after_the_big_map(self, main, monkeypatch):
        # Only a landing is known, the straight walk from it stalls, the big map gets her there and no marker shows: a
        # step that does not move on then has its own reason
        goal = SimpleNamespace(kind='landing', plane=101000, position=(0., 0.), radius=2., height=None)
        monkeypatch.setattr(story, 'step_objectives', lambda *args: [])
        monkeypatch.setattr(story, 'load_walk', lambda plane: plane)
        main.story_goal, main.is_story_dungeon = lambda objectives: goal, lambda: False
        main.story_goto = lambda *args, **kwargs: True
        main.story_act = lambda state, fight=False: main.places.append('act')
        main.looks = [(171, self.AHEAD)]

        def goto(state):
            assert main.story_way_blocked
            main.places.append('big map')
            monkeypatch.setattr(story, 'quest_marker', lambda image, kind: None)

        main.story_target_goto = goto
        main.story_step_do(SimpleNamespace(quest=SimpleNamespace(type=1), step=None, target=None, window=None, goto=''))
        assert main.places == ['big map', 'act'] and not main.story_way_blocked

    def test_place_on_the_minimap(self, main):
        main.story_minimap_target = lambda plane, marker: (5., 6.)
        main.story_marker_goto(None, 101000, QuestMarker(point=self.AHEAD, distance=30))
        assert main.places == [('grid', (5., 6.))]

    def test_no_grid(self, main):
        # Inside a house nothing but the marker shows the way
        main.looks = [(30, self.AHEAD)]
        main.story_marker_goto(None, None, QuestMarker(point=self.AHEAD, distance=30))
        assert not main.places and main.story_way_blocked

    @pytest.mark.parametrize('read, sure, distance', [
        ((7, 176, 176), True, 176), ((7, 176, 176), False, 7), ((7, 60, 176, 17, 176), True, 17)])
    def test_sure(self, main, read, sure, distance):
        main.looks = [(d, self.AHEAD) for d in read]
        assert main.story_marker(sure=sure).distance == distance


def test_found_by_in_the_log():
    assert str(QuestMarker(point=(640, 300), distance=9)) == 'QuestMarker((640, 300), 9m)'
    assert str(QuestMarker(point=(640, 300), distance=9, found='leaves')).endswith('9m, by its leaves)')
