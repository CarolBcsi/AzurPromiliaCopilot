import pytest
from alasio.testing.screenshot import image

from tasks.story.marker import QuestMarker, quest_marker, quest_markers
from tasks.story.story import StoryQuest


class TestMarker:
    @image('story/marker_ahead.webp')
    def test_ahead(self, main: StoryQuest):
        # 寻找可疑的营地 784 m away, a little left of the centre
        marker = quest_marker(main.device.image)
        assert marker.distance == 784
        assert marker.point == pytest.approx((445, 321), abs=4)
        assert marker.side == ''
        assert -15 < marker.bearing < -9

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
        assert -25 < marker.bearing < -18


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
    # 10 m behind, held low in the middle inside 弗利斯领主家 (live 12-04): behind, not ahead
    behind = QuestMarker(point=(566, 556), distance=10)
    assert behind.held and abs(behind.bearing) > 150
    # Near at a side edge while following an NPC (live 12-04): held, the bearing is its side
    near = QuestMarker(point=(1054, 314), distance=5)
    assert near.held and near.side == 'right' and near.bearing == pytest.approx(90, abs=5)
    assert QuestMarker(point=(445, 321), distance=784).bearing == pytest.approx(-12, abs=2)
