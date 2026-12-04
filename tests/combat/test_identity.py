import os

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from tasks.combat.combat import Combat
from tasks.combat.controller import SKILL_BRIGHT, SKILL_DIM
from tasks.combat.identity import TeamLearner, skill_icons

TEAM = (101010, 109001, 199001)
COLLECTION = os.path.join(os.path.dirname(__file__), '..', '..', 'collection', 'combat')


def lit(name, hero):
    """The lit share of the skill icon of `hero` on a golden frame"""
    return skill_icons().match(image_load(os.path.join(COLLECTION, f'{name}.webp')), TEAM)[hero][1]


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


class TestSkillReading:
    def test_cast(self):
        # 涂山小玉 just cast on 塑流 V (16 s to go, the icon drawn dark) against her ready icon
        assert lit('abyss_v_cooling', 101010) / lit('hud_xiaoyu', 101010) < SKILL_DIM

    def test_charges(self):
        # 末音 on 塑流 VI: one charge left still reads ready (the time to the next one over the icon), none left dark
        two = lit('hud_moyin', 109001)
        assert lit('skill_moyin_one', 109001) / two >= SKILL_BRIGHT
        assert lit('skill_moyin_none', 109001) / two < SKILL_DIM

    def test_own_icon_first(self):
        # The icon of the member on the field matches it best among the team, ready or dark
        for name, hero in (('hud_xiaoyu', 101010), ('abyss_v_cooling', 101010), ('skill_moyin_none', 109001),
                           ('skill_moyin_one', 109001), ('hud_avatar', 199001)):
            matches = skill_icons().match(image_load(os.path.join(COLLECTION, f'{name}.webp')), TEAM)
            assert max(matches, key=lambda h: matches[h][0]) == hero, name
