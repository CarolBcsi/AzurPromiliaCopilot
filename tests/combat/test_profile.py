from tasks.combat.keywords import CharacterKit
from tasks.combat.profile import character_profile


class TestProfiles:
    def test_every_character(self):
        # Every playable character of the data gets a kit profile, none is written by hand
        profiles = [character_profile(kit.id) for kit in CharacterKit.instances.values()]
        assert len(profiles) == 24
        assert all(p.supported == 'kit' and p.skill_cd > 0 for p in profiles)

    def test_two_charges_and_follow_ups(self):
        # 末音: 星鸣技可充能2次, attack during it and after her entry derive follow-ups
        p = character_profile(109001)
        assert (p.skill_cd, p.skill_charges, p.skill_followup) == (15., 2, True)
        assert (p.swap, p.swap_cd, p.swap_followup) == ('entry', 24., True)
        assert not p.is_support

    def test_support(self):
        # The avatar: her skill and her exit give the team 24 s, a support fielded for visits
        for hero in (199001, 199002):
            p = character_profile(hero)
            assert p.swap == 'exit' and p.skill_team_buff == 24. and p.swap_team_buff == 24.
            assert p.is_support

    def test_hold(self):
        # 涂山小玉: an entry character whose attacks hold into heavy attacks
        p = character_profile(101010)
        assert (p.skill_cd, p.swap, p.hold_heavy, p.is_support) == (16., 'entry', True, False)

    def test_ultimate_state(self):
        # 涂山小玉: her ultimate gives 「与君结缘」 for 10 s, holding attack then makes her empowered attacks; a hold
        # after her skill derives a special heavy attack
        p = character_profile(101010)
        assert (p.ultimate_state, p.state_seconds, p.state_inherited, p.state_hold) == ('与君结缘', 10., False, True)
        assert p.skill_hold
        # 莉莉: 「意志」 24 s, kept by the team after a switch
        p = character_profile(102001)
        assert (p.ultimate_state, p.state_seconds, p.state_inherited, p.state_hold) == ('意志', 24., True, False)
        # 末音: no state, no hold
        p = character_profile(109001)
        assert (p.ultimate_state, p.state_hold, p.skill_hold) == ('', False, False)

    def test_team_buff_of_the_ultimate(self):
        # 全队伤害提高 on the ultimate: fielded for a visit unless the position is a damage dealer's
        for hero, seconds in ((101014, 24.), (108002, 24.), (112001, 15.)):
            p = character_profile(hero)
            assert (p.ultimate_team_buff, p.team_buff, p.is_support) == (seconds, seconds, True), p.name
        # 源千代 deals the damage, 591 % with one chain, 兰香子 209 %
        p = character_profile(104001)
        assert (p.is_support, p.position, p.chain) == (False, 1, 591.)
        assert character_profile(101014).chain == 209.
        damage = [character_profile(k.id) for k in CharacterKit.instances.values() if k.position in (1, 3)]
        assert len(damage) >= 8 and not any(p.ultimate_team_buff and p.is_support for p in damage)

    def test_unknown(self):
        p = character_profile(999999)
        assert p.supported == 'generic'
