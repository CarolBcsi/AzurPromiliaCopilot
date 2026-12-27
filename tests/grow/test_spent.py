"""
What a run of Grow spends, compared with what it spent before the run was made faster.

spent.json was written by the code of 2026-12-23 before that (commit 78dbe510): the account of that morning, whose
raises are those of the production log of 05:21-05:37, and random ones. Every tap that gives something away has to be
the same, in the same order, and the account the same afterwards.

    APC_SPENT_WRITE=1 pytest tests/grow/test_spent.py      only where another spending is meant
"""
import json
import os

import pytest

from tasks.grow.gear import GEAR_SLOT_IDS
from tasks.grow.grow import Seen
from tasks.grow.keywords import ExpItem, Gear
from tasks.planner.model import EXP, FRUIT, GearState, Plan, item_amount, item_key
from tests.grow.account_sim import grow_on, grow_run, morning, random_account

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'spent.json')
SEEDS = 60


def accounts():
    return {'morning': morning, **{f'random {seed}': lambda seed=seed: random_account(seed) for seed in range(SEEDS)}}


def spent_of(clock, monkeypatch, account, **screen):
    """What the run gave away in its order, the account after it, and what it noted as short"""
    main, sim = grow_on(clock, monkeypatch, account)
    for key, value in screen.items():
        setattr(sim, key, value)
    uni = account.uni
    grow_run(main)
    assert sim.wrong == []
    # The log books every 尤尼 that left the account
    assert main.spending.uni == uni - account.uni
    return {'spent': sim.spent, 'after': account.summary(), 'short': sorted(main.short)}, sim


@pytest.mark.skipif(not os.environ.get('APC_SPENT_WRITE'), reason='writes the file the other tests compare with')
def test_write(clock, monkeypatch):
    out = {}
    for name, account in accounts().items():
        with monkeypatch.context() as patch:
            out[name] = spent_of(clock, patch, account())[0]
    with open(FILE, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))


@pytest.fixture(scope='module')
def expected():
    with open(FILE, encoding='utf-8') as f:
        return json.load(f)


@pytest.mark.parametrize('name', accounts())
def test_same(clock, monkeypatch, expected, name):
    result, _ = spent_of(clock, monkeypatch, accounts()[name]())
    for key, value in expected[name].items():
        assert result[key] == value, key


SOME = ['morning', *(f'random {seed}' for seed in range(0, SEEDS, 5))]


@pytest.mark.parametrize('name', SOME)
@pytest.mark.parametrize('screen', [
    # '231' for 2/31, the larger look has the slash
    {'blur': 'small'},
    # Too few of a material and not seen red
    {'no_red': True},
    # No ring found on the roster: every character is selected and read
    {'no_ring': True},
    # A tap in the middle of ten is not taken: the rest one by one
    {'lost': {4}},
    # The tab shows the pieces of the member before for a while after the ring moved (review of 12-23: 1.6 s was enough
    # to raise the piece of another one)
    {'follow': 1.3}, {'follow': 1.6}, {'follow': 2.0},
    # The slots of the tab 装备 open the 灵子 while it fades in, whether its pieces are in sight or not
    {'fade': 1.0}, {'fade': 1.0, 'fade_seen': True},
], ids=['blur', 'no red', 'no ring', 'lost tap', 'tab 1.3 s late', 'tab 1.6 s late', 'tab 2 s late', 'fading',
        'fading seen'])
def test_same_on_a_bad_screen(clock, monkeypatch, expected, name, screen):
    result, _ = spent_of(clock, monkeypatch, accounts()[name](), **screen)
    for key, value in expected[name].items():
        assert result[key] == value, key


@pytest.mark.parametrize('name', SOME)
def test_booked_into_the_plan(clock, monkeypatch, name):
    # What is not in the bag any more afterwards, in the units of the plan. Its stock and needs are left alone
    account, plan = accounts()[name](), Plan(stock={('common_item', 1720002): 161})

    def owned():
        exp = {('common_item', ExpItem.find(ident).item): n for ident, n in account.exp_items.items()}
        return account.bag | exp

    before = owned()
    taken = []
    monkeypatch.setattr('tasks.grow.character.plan_load', lambda config: plan)
    monkeypatch.setattr('tasks.grow.character.particle_take', lambda config, refs: taken.extend(refs))
    spent_of(clock, monkeypatch, account)
    after, used = owned(), {}
    for key, n in before.items():
        if n > after[key]:
            item = item_key(key)
            used[item] = used.get(item, 0) + item_amount((*key, n - after[key]))
    if account.settings.get('GearOrder') == 'all':
        # The pieces are not read there, what their levels took is not known
        used = {item: n for item, n in used.items() if item in (EXP, FRUIT)}
    assert plan.spent == used and plan.stock == {('common_item', 1720002): 161}
    # The particles saved are lowered by the same, gear takes them too
    lowered = Plan()
    lowered.spend(taken)
    assert lowered.spent == used
    if name == 'morning':
        assert {EXP, FRUIT} < set(used) and any(table == 'currency' for table, _ in used)
    assert Plan.from_json(plan.to_json()).spent == used


def test_faster(clock, monkeypatch):
    # 651 s before
    start = clock.now
    _, sim = spent_of(clock, monkeypatch, morning())
    assert clock.now - start < 450
    # 150 of them are the level of a piece during the flash after a tap on 强化
    assert sim.reads < 810


def test_last_level_is_in_the_log(clock, monkeypatch):
    # Above 1,000,000 尤尼 the pill is abbreviated: the last level of a piece was missing in the log
    main, _ = grow_on(clock, monkeypatch, morning())
    grow_run(main)
    assert any('row 2 slot 5: Lv10 -> Lv12, 0 exp, 19000 尤尼' in change for change in main.spending.changes)


def test_equip_forgets_what_was_worn(clock, monkeypatch):
    # 一键装备 moves pieces and 灵子 between the members: what was read before it is read again
    main, _ = grow_on(clock, monkeypatch, morning())
    main.seen[0] = Seen(soul=((80, 80, 0, 0), None))
    main.gear_worn[0] = ('源千代', ())
    monkeypatch.setattr(main, 'gear_equip', lambda row: row == 0)
    monkeypatch.setattr(main, 'gear_worn_read', lambda row: None)
    monkeypatch.setattr(main, 'grow_gear_guide', lambda rows, player_level: None)
    main.grow_team_gear(55)
    assert main.gear_worn == {}
    assert main.seen[0].soul is None
    assert main.raised == {0}


@pytest.mark.parametrize('tap', range(1, 40, 3))
def test_same_with_a_lost_tap_on_the_roster(clock, monkeypatch, expected, tap):
    # 12-23 05:36: the tap on 枫糖 Lv34 was not taken, the Lv70 selected before was read as her and raised instead
    result, sim = spent_of(clock, monkeypatch, morning(), roster_lost={tap})
    for key, value in expected['morning'].items():
        assert result[key] == value, key


def test_no_character_in_the_row(clock, monkeypatch):
    account = morning()
    del account.who[5:]
    main, sim = grow_on(clock, monkeypatch, account)
    main.character_enter()
    assert main.character_select(4)[0] == 70
    assert main.character_select(5) == (0, 0, 0)


def test_daily_level_up_of_another_character(clock, monkeypatch):
    # The level read before is not the one on the panel: nothing is given
    main, sim = grow_on(clock, monkeypatch, morning())
    main.character_enter()
    main.seen.update({row: Seen(level=(70, 0)) for row in range(3)})
    monkeypatch.setattr(main, 'character_pick', lambda row: setattr(sim, 'row', 6))
    main.grow_daily_hero(56)
    assert sim.spent == []


@pytest.mark.parametrize('name', accounts())
def test_tab_far_behind(clock, monkeypatch, name):
    # 3 s late: a piece or a 灵子 may stay where it is, none of another member is raised. Not true at 4 s: what a member
    # wears is then itself read from the page of the one before, and the comparison agrees with it
    main, sim = grow_on(clock, monkeypatch, accounts()[name]())
    sim.follow = 3.
    grow_run(main)
    assert [wrong for wrong in sim.wrong if wrong.startswith(('gear', 'soul'))] == []


class TestGearTaps:
    """Taps on 强化 of one piece, with what its levels cost and more"""

    @staticmethod
    def enhance(clock, monkeypatch, uni, goal, level=5, lost=(), delay=0., host=(0.3, 0.2)):
        account = morning()
        row, slot, (ident, _, quality) = next(
            (row, slot, piece) for row, who in enumerate(account.who) for slot, piece in who.gear.items()
            if Gear.find(piece[0]).max_level >= 12)
        gear = Gear.find(ident)
        account.who[row].gear[slot] = [ident, level, quality]
        account.uni = uni
        account.bag = {(table, item): 9999 for step in gear.levels[level:] for table, item, _ in step}
        main, sim = grow_on(clock, monkeypatch, account)
        sim.enhance_lost, sim.enhance_delay = set(lost), delay
        sim.screenshot_cost, sim.ocr_cost = host
        gained = main.gear_enhance(row, GEAR_SLOT_IDS.index(slot), 0, goal=goal, gear=gear, level=level)
        paid = sum(step[-1][2] for step in gear.levels[level:level + gained])
        assert sim.wrong == [] and account.uni == uni - paid
        assert account.who[row].gear[slot][1] == level + gained
        return gained, sim

    @pytest.mark.parametrize('uni', [900_000, 5_000_000], ids=['exact', 'abbreviated'])
    @pytest.mark.parametrize('level, goal', [(0, 1), (0, 5), (5, 12)])
    @pytest.mark.parametrize('host', [(0.1, 0.03), (0.15, 0.05), (0.3, 0.05), (0.3, 0.2), (0.6, 0.4)])
    def test_no_tap_into_the_flash(self, clock, monkeypatch, uni, level, goal, host):
        # Issue #75: the 尤尼 drop at once, the next tap fell into the flash, nine of nine pieces stopped at +1.
        # On a fast host one made as soon as the level had turned was lost too, the stats still faded in
        gained, sim = self.enhance(clock, monkeypatch, uni, goal, level, host=host)
        assert (gained, sim.enhance_taps, sim.flash_taps) == (goal - level, goal - level, 0)

    @pytest.mark.parametrize('uni', [900_000, 5_000_000], ids=['exact', 'abbreviated'])
    @pytest.mark.parametrize('lost', [{1}, {2}, {1, 3}])
    def test_a_lost_tap_is_made_again(self, clock, monkeypatch, uni, lost):
        gained, sim = self.enhance(clock, monkeypatch, uni, 7, lost=lost)
        # Never a level more than decided on
        assert (gained, sim.enhance_taps) == (2, 2 + len(lost))

    @pytest.mark.parametrize('uni', [900_000, 5_000_000], ids=['exact', 'abbreviated'])
    @pytest.mark.parametrize('delay', [3, 5, 7, 7.7, 9])
    def test_slow_server(self, clock, monkeypatch, uni, delay):
        gained, sim = self.enhance(clock, monkeypatch, uni, 7, delay=delay)
        assert (gained, sim.enhance_taps) == (2, 2)
        # Bought levels are out of the click record, also those that took the second wait
        assert sim.records_removed.count('GEAR_ENHANCE_CONFIRM') == 2

    def test_taps_that_do_nothing_end(self, clock, monkeypatch):
        gained, sim = self.enhance(clock, monkeypatch, 900_000, 9, lost={2, 3})
        assert (gained, sim.enhance_taps) == (1, 3)


class TestUnclearCount:
    """
    12-28 04:25: 暗华缭乱 +11 of the damage dealer needs 8 萦光的灵粹, 7 are there. Read as '718' and not seen red,
    强化 was tapped twice for nothing, then 未尽的荒路 +9 of another member took 6 of the 7
    """
    WEAPON, PANTS, SHARD = 1468011, 1371811, ('common_item', 1600034)

    def run(self, clock, monkeypatch, shards, bag, **screen):
        """
        Args:
            shards (int): 萦光的灵粹 owned
            bag (int | None): As the Planner read them, None for no look into the bag
        """
        account = morning()
        # 灵子 and 等级 are not what this is about
        account.settings = {'TeamGear': True}
        account.bag = {(table, item): 99999 for ident in (self.WEAPON, self.PANTS)
                       for step in Gear.find(ident).levels for table, item, _ in step}
        account.bag[self.SHARD] = shards
        dealer, _, other = account.who[:3]
        dealer.gear = {1: [self.WEAPON, 11, 5]}
        account.who[1].gear = {}
        other.gear = {3: [self.PANTS, 9, 4]}
        main, sim = grow_on(clock, monkeypatch, account)
        for key, value in screen.items():
            setattr(sim, key, value)
        monkeypatch.setattr(main, 'gear_bag_count', lambda item: bag if item == self.SHARD or bag is None else 99999)
        main.grow_team_gear(55)
        return dealer.gear[1][1], other.gear[3][1], sim

    @pytest.mark.parametrize('screen', [
        {}, {'blur': 'small'}, {'blur': 'small', 'no_red': True}, {'blur': True}, {'blur': True, 'no_red': True}])
    @pytest.mark.parametrize('bag', [7, None, 3, 30])
    def test_short(self, clock, monkeypatch, screen, bag):
        # The bag says the same, nothing, or something else: neither piece is raised, and 强化 never tapped
        weapon, pants, sim = self.run(clock, monkeypatch, 7, bag, **screen)
        assert (weapon, pants, sim.enhance_taps, sim.wrong) == (11, 9, 0, [])

    @pytest.mark.parametrize('blur, bag, expected', [
        # The levels behind +12 need another item
        (False, None, 15), ('small', None, 15), (True, 9, 15), (True, 40, 15),
        # The two do not settle it
        (True, None, 11), (True, 5, 11)])
    def test_enough(self, clock, monkeypatch, blur, bag, expected):
        weapon, pants, sim = self.run(clock, monkeypatch, 9, bag, blur=blur)
        assert (weapon, sim.wrong) == (expected, [])
        # The one left keeps the item for the weapon in either case
        assert pants == 9

    def test_vain_taps(self, clock, monkeypatch):
        # '718' and 71 in the bag of the plan: believed, and wrong. The pieces behind still leave them alone
        weapon, pants, sim = self.run(clock, monkeypatch, 7, 71, blur=True, no_red=True)
        assert (weapon, pants, sim.enhance_taps) == (11, 9, 2)


@pytest.mark.parametrize('seen, tabs', [(False, 0), (True, 1)])
@pytest.mark.parametrize('level', [3, 4])
def test_slot_of_a_tab_fading_in(clock, monkeypatch, seen, tabs, level):
    # 12-28 04:46: the tap on the slot opened the 灵子. Pieces not in sight yet are waited for; where they are, the tab
    # of the slot is opened on 装备替换 itself, without the way back
    account = morning()
    ident = account.who[0].gear[1][0]
    account.who[0].gear[1][1] = level
    account.bag = {(table, item): 9999 for step in Gear.find(ident).levels for table, item, _ in step}
    main, sim = grow_on(clock, monkeypatch, account)
    sim.page, sim.fade, sim.fade_seen = 'character', 1.0, seen
    main.gear_worn[0] = tuple(GearState(slot, piece[0], piece[1]) for slot, piece in account.who[0].gear.items())
    assert main.gear_enhance(0, 2, 0, goal=5, gear=Gear.find(ident), level=level) == 5 - level
    clicks = [str(click) for click in sim.clicks]
    assert sum(click.startswith('GEAR_SLOT_') for click in clicks) == 1
    assert sum(click.startswith('REPLACE_TAB_') for click in clicks) == tabs
    assert sim.wrong == []
