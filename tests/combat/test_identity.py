from alasio.testing.screenshot import image

from tasks.combat.combat import Combat
from tasks.combat.identity import TeamLearner, skill_icons

TEAM = (101010, 109001, 199001)


class TestIdentify:
    @image('combat/hud_xiaoyu.webp')
    def test_xiaoyu(self, main: Combat):
        # 塑流圜影V, 涂山小玉 on the field: her skill 落花影 on the button
        assert skill_icons().identify(main.device.image)[0] == 101010
        assert skill_icons().identify(main.device.image, TEAM)[0] == 101010

    @image('combat/hud_moyin.webp')
    def test_moyin(self, main: Combat):
        assert skill_icons().identify(main.device.image)[0] == 109001

    @image('combat/hud_avatar.webp')
    def test_avatar(self, main: Combat):
        # The avatar: 199001 and 199002 share the icon, the team tells which
        hero, score = skill_icons().identify(main.device.image, TEAM)
        assert hero == 199001 and score >= 0.45

    def test_every_character_has_an_icon(self):
        assert len(skill_icons().templates) == 23


class TestTeamLearner:
    def test_votes(self):
        learner = TeamLearner()
        learner.add(1, 101010)
        learner.add(1, 101010)
        assert learner.hero(1) is None
        learner.add(1, 101010)
        assert learner.hero(1) == 101010
        # A misread among many does not change it
        learner.add(1, 112002)
        assert learner.hero(1) == 101010
        learner.add(2, 109001)
        assert learner.team() == {1: 101010}
        assert learner.slot_of(101010) == 1
        # Unread looks are no votes
        learner.add(None, 109001)
        learner.add(3, None)
        assert learner.team() == {1: 101010}
