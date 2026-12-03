from tasks.grow.keywords import ExpItem, GrowLine
from tasks.grow.plan import Member, cheapest_level_up, exp_plan, plan_exp, spendable, team_target

CRYSTAL = {i.exp: i for i in ExpItem.of('hero_soul')}


def stock(n100=0, n500=0, n2000=0, n5000=0):
    return {CRYSTAL[100]: n100, CRYSTAL[500]: n500, CRYSTAL[2000]: n2000, CRYSTAL[5000]: n5000}


class TestLine:
    def test_hero_curve(self):
        hero = GrowLine.hero()
        # The avatar on 2026-12-03: Lv31 348/2200, cap 50 at 星识等级 22
        assert hero.exp_to(31, 348, 32) == 1852
        assert hero.exp_to(31, 348, 50) == 58552
        assert hero.level_limit(22) == 50
        assert hero.level_limit(30) == 60
        assert hero.level_limit(30, rank=0) == 50
        assert hero.ranks[0].world_difficulty == 3
        assert ('currency', 2, 20000) in hero.ranks[0].cost

    def test_level_after(self):
        hero = GrowLine.hero()
        assert hero.level_after(1, 0, 100, 50) == (6, 0, 0)
        # The exp over the cap is lost
        assert hero.level_after(48, 0, 9000, 50) == (50, 0, 1100)

    def test_kibo_and_soul(self):
        assert GrowLine.kibo().level_limit(22) == 50
        soul = GrowLine.soul(3)
        assert soul.ranks[0].level_cap == 30 and soul.ranks[0].player_level == 20
        assert soul.level_limit(22, rank=2) == 50

    def test_items(self):
        assert [i.exp for i in ExpItem.of('hero_soul')] == [100, 500, 2000, 5000]
        assert [i.cn for i in ExpItem.of('kibo')] == ['淡味星语果', '微甜星语果', '清甜星语果', '甘甜星语果']


class TestPlan:
    def test_exact(self):
        plan = exp_plan(58552, stock(50, 40, 20, 8))
        assert plan_exp(plan) == 58600
        assert plan == {CRYSTAL[5000]: 8, CRYSTAL[2000]: 9, CRYSTAL[500]: 1, CRYSTAL[100]: 1}

    def test_small(self):
        assert exp_plan(10, stock(50, 40, 20, 8)) == {CRYSTAL[100]: 1}
        assert plan_exp(exp_plan(1852, stock(50, 40, 20, 8))) == 1900

    def test_least_overflow_with_big_items_only(self):
        assert exp_plan(1852, stock(0, 0, 3, 1)) == {CRYSTAL[2000]: 1}

    def test_not_enough(self):
        assert exp_plan(200000, stock(1, 2, 3, 4)) == stock(1, 2, 3, 4)

    def test_nothing(self):
        assert exp_plan(1000, stock()) == {}
        assert exp_plan(0, stock(5, 5, 5, 5)) == {}

    def test_reserve(self):
        assert spendable(stock(1, 5, 2, 0), 2) == stock(0, 3, 0, 0)

    def test_team_target(self):
        assert team_target([31, 48, 50], recommended=30) == 50
        assert team_target([40, 40, 40], recommended=45) == 45
        assert team_target([31, 48, 50], recommended=30, target=40) == 40


class TestCheapest:
    def test_team_first(self):
        hero = GrowLine.hero()
        members = [Member(hero, 31, 348, 50, 0, team=True), Member(hero, 50, 0, 50, 2, team=True),
                   Member(hero, 1, 0, 50, 6)]
        member, plan = cheapest_level_up(members, stock(50, 40, 20, 8))
        assert member.index == 0
        assert plan_exp(plan) == 1900

    def test_others_when_the_team_is_capped(self):
        hero = GrowLine.hero()
        members = [Member(hero, 50, 0, 50, 2, team=True), Member(hero, 10, 0, 50, 5), Member(hero, 1, 0, 50, 6)]
        member, plan = cheapest_level_up(members, stock(50, 40, 20, 8))
        assert member.index == 6
        assert plan == {CRYSTAL[100]: 1}

    def test_none(self):
        hero = GrowLine.hero()
        assert cheapest_level_up([Member(hero, 50, 0, 50, 2, team=True)], stock(5)) is None
        assert cheapest_level_up([Member(hero, 31, 348, 50, 0, team=True)], stock(1)) is None
