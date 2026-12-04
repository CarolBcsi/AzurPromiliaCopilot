import pytest
from alasio.testing.screenshot import image

from tasks.story.marker import quest_marker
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
        # The target behind on the right: the star held at the right edge with an arrow, 687 m
        marker = quest_marker(main.device.image)
        assert marker.distance == 687
        assert marker.side == 'right'
        assert marker.bearing == 90

    @image('story/marker_low.webp')
    def test_over_skills(self, main: StoryQuest):
        # Low on the right, next to the skill cluster, 809 m
        marker = quest_marker(main.device.image)
        assert marker.distance == 809
        assert marker.side == ''
        assert marker.bearing > 15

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
