"""
KiboCatch.ShinyBossAction 'catch': a 异色 or 星彩 elite is hit down to its card mark, and never dies of a strike the
numbers would have forbidden. The fight is a model with the numbers of the logs of 12-16 to 12-25: a strike of 兰香子
took 0.6 to 1.1 % of an elite, the last one of the four of an attack 4.1 to 4.7 %, a broken enemy takes 2.5 times as
much.
"""
import random
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from module.config.config import Config
from tasks.combat.boss_catch import boss_bar
from tasks.combat.field import FIGHT_ATTACK, FIGHT_LOCKON, FieldCombat
from tasks.kibo import elite_weaken
from tasks.kibo.elite_weaken import EXTRAS, FLOOR, MISSES, PAST, STRIKES, EliteHits
from tasks.kibo.plate import kibo_level_plates
from tasks.kibo.special import FLASH, OFF_COLOR, RARE, STAR_COLOR
from tasks.kibo.special_catch import SpecialKiboCatch
from tasks.world.keywords import WorldBoss

ELITE = WorldBoss.find('蓝羽西格尼')
NAME = '星彩蓝羽西格尼'
PLATE = SimpleNamespace(icon=(600, 300), level=True)


def frame(name):
    return cv2.cvtColor(cv2.imread(f'collection/{name}.webp'), cv2.COLOR_BGR2RGB)


class Finger:
    """The device of the model: a tap on a button of the fight, a look that takes 0.3 s"""

    def __init__(self, fight):
        self.fight, self.image, self.points = fight, np.zeros((720, 1280, 3), np.uint8), []
        self.image_late = 0.

    @property
    def touch(self):
        return self

    def down(self, x, y):
        self.fight.pressed((x, y))
        return self

    def up(self):
        return self

    def commit(self):
        return self

    def wait(self, ms):
        self.fight.seconds(ms / 1000)
        return self

    def send(self):
        pass

    def click(self, button):
        self.fight.pressed(button)

    def screenshot(self):
        self.fight.seconds(0.3)

    def stuck_record_clear(self):
        pass

    def stuck_record_add(self, button):
        pass

    def click_record_remove(self, button):
        pass


class Fight(SpecialKiboCatch):
    """
    Args:
        one (tuple): Least and most a single strike takes
        last (tuple): The last one of four
        crit (float): Times as much one in five takes
        cards (list): Results of catch(), the last one stays
    """

    def __init__(self, clock, seed=0, one=(.006, .011), last=(.041, .047), crit=1., cards=('caught',)):
        super().__init__(Config('template'), device=Finger(self))
        self.clock, self.random = clock, random.Random(seed)
        self.one, self.last, self.crit, self.cards = one, last, crit, list(cards)
        self._special_elite, self._special_zero_why = ELITE, 'hp'
        self.life, self.lowest, self.due, self.stage, self.tapped, self.tough = 1., 1., [], 0, -9., 1.
        self.name, self.own, self.slot, self.locked, self.hp = NAME, 'away', 2, False, 1.
        self.plates, self.others, self.at, self.reach, self.shown = [], [], ELITE.position, True, True
        # (its HP, plates, own kibo, slot, name) at each strike, (test, change) to come, steps, its HP at each card
        self.struck, self.events, self.steps, self.thrown = [], [], [], []
        # Seconds a break lasts at least
        self.breaks = 8.
        # Star-link shows 血量过高 above that, and its HP when it did
        self.catch_at, self.zeros = .3, []
        self.fights = False
        # The word 「FURY」 shows, lock-on is refused, a tap on it turns the camera to that plate
        self.fury, self.refused, self.behind = False, False, []
        # Taps on the guide card, which shows as the picture of the device
        self.closed = []
        self.frames, self.runs, self.sent, self.stopped = [], [], [], ''
        # Seconds after a tap in which another one is lost
        self.deaf = .6
        self.__dict__['minimap'] = SimpleNamespace(position=self.at, plane=ELITE.plane_id, update=self.look_place)
        self.__dict__['joystick'] = SimpleNamespace(
            camera=0., steer=lambda way, run: self.runs.append(way), release=lambda: self.runs.append(None),
            dash=lambda: self.runs.append('dash'))

    def seconds(self, seconds):
        self.clock.sleep(seconds)
        now = self.clock.perf_counter()
        for at, share in [due for due in self.due if due[0] <= now]:
            self.due.remove((at, share))
            self.life -= share
        self.lowest = min(self.lowest, self.life)
        if self.tough <= .1 and now - self.tapped > self.breaks:
            self.tough = 1.
        for event in [event for event in self.events if event[0](self)]:
            self.events.remove(event)
            event[1](self)

    @property
    def card(self):
        return bool(self.device.image.any())

    def pressed(self, button):
        if 'GUIDE_CARD_CLOSE' in str(button):
            assert self.runs[-1:] in ([], [None]), 'she still runs'
            self.closed.append(self.clock.perf_counter())
            self.device.image = np.zeros_like(self.device.image)
            return
        assert not self.card, 'nothing else is pressed under the card'
        assert not self.fury, 'nothing is pressed in its rage'
        if button == FIGHT_LOCKON:
            self.locked = not self.locked and not self.refused
            self.plates, self.behind = self.behind or self.plates, []
            return
        assert button == FIGHT_ATTACK, 'nothing else hits it'
        assert self.locked, 'never without lock-on'
        now = self.clock.perf_counter()
        self.sent.append((now, round(self.tough, 2), round(self.life, 3)))
        if now - self.tapped < self.deaf:
            return
        self.stage = self.stage % 4 + 1 if now - self.tapped < 1.6 else 1
        self.tapped = now
        if not self.reach:
            return
        share = self.random.uniform(*(self.last if self.stage == 4 else self.one))
        share *= self.crit if self.random.random() < .2 else 1.
        self.tough = max(self.tough - .02, 0.)
        self.due.append((now + self.random.uniform(.3, .9), share * (2.5 if self.tough <= .1 else 1.)))
        self.struck.append((round(self.life, 3), len(self.plates), self.own, self.slot, self.name))

    def bar(self):
        if not self.fights or not self.shown or self.life <= 0 or self.card:
            return None
        last = round(max(self.life + self.random.uniform(-.002, .002), 0.), 4)
        # The icon of the mark hides the end of the bar
        return SimpleNamespace(last=.272 if .272 < last <= .324 else last, lives=1, shield=False)

    def look_place(self, image, rotation=True):
        self.seconds(.8)
        self.minimap.position = self.at
        return SimpleNamespace(camera=0.)

    def loop(self, timeout=None, skip_first=True, **kwargs):
        end = self.clock.perf_counter() + timeout
        while self.clock.perf_counter() < end:
            if not skip_first:
                skip_first = True
            else:
                self.device.screenshot()
            yield self.device.image

    def goto(self, *waypoints):
        self.fights = True
        return ['arrive'] * len(waypoints)

    def joystick_hold(self, dx, dy, duration):
        self.steps.append((dx, dy))
        self.seconds(duration)

    def catch(self, **kwargs):
        assert kwargs['throws'] == 1 and kwargs['stop_on_escape'] and not kwargs['keep_room']
        self.seconds(5)
        self.throws_log, self.aim_zero_why = [], ''
        if self.life > self.catch_at:
            self.zeros.append(round(self.life, 3))
            self.aim_zero_why = 'hp'
            return 'zero_rate'
        self.thrown.append(round(self.life, 3))
        result = self.cards.pop(0) if len(self.cards) > 1 else self.cards[0]
        self.throws_log = [] if result in ('none', 'zero_rate') else [{'result': result}]
        if result == 'caught':
            self.fights, self.caught_kibo = False, SimpleNamespace(cn='蓝羽西格尼')
        return result

    def special_follower_sure(self):
        return self.own == 'away'

    def special_follower_away(self):
        pass

    def special_withdraw(self):
        self.fights = False

    def field_plates_shown(self, starting=True):
        self.seconds(1.)
        return self.plates

    def special_frame(self, what, image=None):
        self.frames.append(what)

    def special_unlimited_end(self, idle):
        return self.stopped

    def special_metres(self):
        return max(abs(self.at[0] - ELITE.position[0]), abs(self.at[1] - ELITE.position[1]))

    ensure_on_foot = special_turn = special_step = lambda self, *args: None
    is_in_main = lambda self: not self.card  # noqa: E731
    is_starlink_open = is_auto_fighting = lambda self: False  # noqa: E731
    is_field_locked_on = lambda self, image=None: self.locked  # noqa: E731
    is_special_hidden = lambda self: self.fights  # noqa: E731
    is_special_caught = lambda self: self.caught_kibo is not None  # noqa: E731
    follower_state = lambda self: self.own  # noqa: E731
    team_active_slot = lambda self: self.slot  # noqa: E731
    is_hp_bar = lambda self: True  # noqa: E731
    hp_ratio = lambda self: self.hp  # noqa: E731


@pytest.fixture
def fight(monkeypatch, clock):
    made = []

    class Letters:
        def __init__(self, image):
            self.name = made[-1].name

        def same(self, image):
            return self.name == made[-1].name

    def read(image):
        made[-1].seconds(.6)
        return made[-1].name

    monkeypatch.setattr(elite_weaken, 'time', SimpleNamespace(time=lambda: 1.798e9 + clock.perf_counter()))
    monkeypatch.setattr(elite_weaken, 'BossLetters', Letters)
    monkeypatch.setattr(elite_weaken, 'boss_name_ocr', read)
    monkeypatch.setattr(elite_weaken, 'boss_bar', lambda image: made[-1].bar())
    monkeypatch.setattr(elite_weaken, 'boss_break_ratio', lambda image, boss_hp: made[-1].tough)
    monkeypatch.setattr(elite_weaken, 'is_fury', lambda image: made[-1].fury and not made[-1].card)
    monkeypatch.setattr(elite_weaken, 'enemy_bars', lambda image, near: made[-1].others)
    monkeypatch.setattr(elite_weaken, 'plate_name', lambda image, plate: made[-1].plate)

    def make(*events, **kwargs):
        made.append(Fight(clock, **kwargs))
        made[-1].plate = '木兜兜'
        made[-1].events = list(events)
        return made[-1]

    return make


def choose(config, action):
    config.cross_set('KiboCatch', 'KiboCatch', 'ShinyBossAction', action)


def below(share):
    return lambda fight: fight.life < share


def change(**values):
    return lambda fight: [setattr(fight, name, value) for name, value in values.items()]


class TestHits:
    def test_three_single_ones_first(self):
        hits = EliteHits(.3)
        assert hits.allowed(.8) == 0, 'nothing is known, and it is not at full HP'
        for hp in (1., .99, .98):
            assert hits.allowed(hp) == 1 and hits.add(1, .01)
        assert hits.allowed(.97) == STRIKES

    def test_near_the_mark_single_ones(self):
        hits = EliteHits(.3)
        for _ in range(3):
            hits.allowed(1.)
            hits.add(1, .01)
        assert hits.allowed(.46) == STRIKES and hits.allowed(.44) == 1 and hits.allowed(.29) == 0
        # Its break is near, or its break bar is not read
        assert hits.allowed(.9) == STRIKES and hits.allowed(.9, steady=False) == 1

    def test_a_miss_is_no_measure(self):
        hits = EliteHits(.3)
        assert hits.allowed(1.) == 1 and hits.add(1, 0.) and hits.singles == 0 and hits.allowed(1.) == 1

    def test_hard_strikes(self):
        """One took 7 %: four of them could kill it, and at 34 % one more"""
        hits = EliteHits(.3)
        for _ in range(3):
            hits.allowed(1.)
            hits.add(1, .07)
        assert hits.allowed(.9) == 1 and hits.allowed(.37) == 1 and hits.allowed(.35) == 0

    def test_broken(self):
        hits = EliteHits(.3)
        for _ in range(3):
            hits.allowed(1.)
            hits.add(1, .03)
        assert hits.allowed(.9, broken=True) == 1 and hits.allowed(.35, broken=True) == 0 and hits.allowed(.35) == 1

    def test_a_strike_at_a_broken_one_counts_as_one(self):
        hits = EliteHits(.3)
        for _ in range(3):
            hits.allowed(1.)
            hits.add(1, .01)
        assert hits.allowed(.35, broken=True) == 1 and hits.add(1, .03, broken=True)
        assert hits.most[1] == pytest.approx(.012) and hits.allowed(.32, broken=True) == 1

    def test_a_hidden_end_of_the_bar(self):
        hits = EliteHits(.3)
        assert [hits.is_hidden(hp) for hp in (.33, .28, .272, .265, .26)] == [False, False, True, True, False]
        # 33 % to somewhere between 27.2 and 32.4 %, and from there to 26 %: at least that much
        assert hits.took(.33, .272) == pytest.approx(.006) and hits.took(.272, .272) == 0
        assert hits.took(.272, .26) == pytest.approx(.012) and hits.took(.5, .4) == pytest.approx(.1)
        hits.allowed(1.)
        hits.add(1, .01)
        assert hits.allowed(.272) == 0 and hits.allowed(.272, above=True) == 1

    def test_more_than_reckoned(self):
        hits = EliteHits(.3)
        hits.allowed(1.)
        hits.add(1, .01)
        assert hits.allowed(.9) == 1 and not hits.add(1, .05)


class TestWho:
    def test_by_the_setting_only(self, fight):
        main = fight()
        # As it is delivered, and with cards only
        assert not main.is_elite_weakened(STAR_COLOR)
        choose(main.config, 'starlink_only')
        assert not main.is_elite_weakened(STAR_COLOR)
        choose(main.config, 'catch')
        assert main.is_elite_weakened(STAR_COLOR) and main.is_elite_weakened(OFF_COLOR)

    def test_not_a_flash_one(self, fight):
        """Its name is the ordinary one: nothing in the fight tells them apart"""
        main = fight()
        choose(main.config, 'catch')
        assert not main.is_elite_weakened(FLASH)
        # Unread it may be one
        assert not main.is_elite_weakened('') and not main.is_elite_weakened(RARE)

    def test_not_at_another_zero(self, fight):
        main = fight()
        choose(main.config, 'catch')
        main._special_zero_why = 'level'
        assert not main.is_elite_weakened(STAR_COLOR)
        main._special_zero_why, main._special_elite = 'hp', None
        assert not main.is_elite_weakened(STAR_COLOR)

    @pytest.fixture
    def alone(self, fight, monkeypatch):
        """An elite to be weakened, its own row in the record and its own mark on the big map"""
        main = fight()
        choose(main.config, 'catch')
        x, z = ELITE.position
        main.record = [dict(plane=ELITE.plane_id, x=x + 3, z=z, species=ELITE.pet, kind=STAR_COLOR, y=None)]
        main.marks = [['special_kibo', x, z + 4, 0, 0, 1, 0]]
        monkeypatch.setattr(
            elite_weaken.SpecialPlaces, 'for_config', lambda config: SimpleNamespace(places=main.record))
        monkeypatch.setattr('tasks.stroll.census.Census.rows', lambda self, plane, kind=None, since=0: main.marks)
        main.rare_near = lambda: None
        assert main.is_elite_weakened(STAR_COLOR)
        return main

    def test_two_markers_before_the_fight(self, alone):
        alone._special_most = 2
        assert not alone.is_elite_weakened(STAR_COLOR)

    def test_a_rare_one_near(self, alone):
        alone.rare_near = lambda: ('rare_kibo', 0., 0., 0)
        assert not alone.is_elite_weakened(STAR_COLOR)

    @pytest.mark.parametrize('away, hit', [(5, False), (35, False), (45, True)])
    def test_another_one_in_the_record(self, alone, away, hit):
        """Also right beside it, if it is another species"""
        x, z = ELITE.position
        alone.record.append(dict(plane=ELITE.plane_id, x=x + away, z=z, species=500213, kind=OFF_COLOR, y=None))
        assert alone.is_elite_weakened(STAR_COLOR) is hit

    @pytest.mark.parametrize('kind, away, hit', [
        ('special_kibo', 25, False), ('rare_kibo', 5, False), ('special_kibo', 45, True), ('chest', 5, True)])
    def test_another_one_on_the_big_map(self, alone, kind, away, hit):
        x, z = ELITE.position
        alone.marks.append([kind, x + away, z, 0, 0, 1, 0])
        assert alone.is_elite_weakened(STAR_COLOR) is hit

    @pytest.mark.parametrize('text, good', [
        (NAME, True), ('异色蓝羽西格尼', True), ('星彩', None), ('星彩环影猴', None), ('蓝羽西格尼', False),
        ('环影猴', False), ('', None), ('是彩蓝羽西格尼', None)])
    def test_name(self, fight, text, good):
        assert fight().is_elite_name(text) is good


class TestFight:
    @pytest.mark.parametrize('seed', range(12))
    def test_to_the_mark_and_caught(self, fight, seed):
        main = fight(seed=seed)
        assert main.elite_weaken() == 'caught'
        assert main.lowest > .2 and len(main.thrown) == 1 and main.thrown[0] <= .3
        assert all(hp >= .3 for hp, *_ in main.struck) and len(main.zeros) <= EXTRAS

    def test_what_is_left_to_judge_it(self, fight):
        main = fight()
        main.elite_weaken()
        assert main.frames[0] == 'elite_begin' and main.frames[-1] == 'elite_caught'
        assert {'elite_act', 'elite_mark', 'elite_card'} < set(main.frames)

    def test_no_strike_without_lock_on(self, fight):
        """Refused for 25 s, as in its rage. Fight.pressed() says no to any strike meanwhile"""
        main = fight((below(.7), change(locked=False, refused=True)))
        main.events.append((lambda fight: fight.refused and fight.clock.perf_counter() - fight.tapped > 25,
                            change(refused=False)))
        assert main.elite_weaken() == 'caught'
        gaps = [b[0] - a[0] for a, b in zip(main.sent, main.sent[1:])]
        assert max(gaps) > 25

    def test_lock_on_refused_for_good(self, fight):
        main = fight()
        main.refused = True
        assert main.elite_weaken() == 'unsure' and not main.sent

    def test_a_plate_behind_the_camera(self, fight):
        """It shows once lock-on turned the view: no strike"""
        main = fight()
        main.behind = [PLATE]
        assert main.elite_weaken() == 'unsure' and not main.sent

    def test_its_rage(self, fight):
        """Nothing is pressed while 「FURY」 shows, see Fight.pressed(). She runs round it, and it goes on after it"""
        main = fight((below(.5), change(fury=True, locked=False, refused=True)))
        main.events.append((lambda fight: len(fight.runs) > 20, change(fury=False, refused=False)))
        assert main.elite_weaken() == 'caught' and main._elite.rages == 1
        assert main.runs[-1] is None and 'elite_rage' in main.frames and 'elite_rage_end' in main.frames

    @pytest.mark.parametrize('lang, name', [('cn', 'base/guide_card_last'), ('jp', 'kiboduel/jp_guide_card_last')])
    @pytest.mark.parametrize('rage', [False, True])
    def test_a_guide_card(self, fight, monkeypatch, lang, name, rage):
        """
        It explains a move of a boss in the middle of the fight (live 12-28 in a crisis). Closed, nothing else is
        pressed under it, and one that comes in its rage does not end that
        """
        from module.base import lang as game
        before = game.game_lang()
        main = fight()

        def card(fight):
            fight.device.image = frame(name)

        if rage:
            main.events = [
                (below(.5), change(fury=True, locked=False, refused=True)), (lambda fight: len(fight.runs) > 10, card),
                (lambda fight: len(fight.runs) > 30, change(fury=False, refused=False))]
        else:
            main.events = [(below(.7), card)]
        game.set_game_lang(lang)
        try:
            assert main.elite_weaken() == 'caught'
        finally:
            game.set_game_lang(before)
        assert len(main.closed) == 1 and main._elite.rages == rage

    def test_a_rage_without_an_end(self, fight):
        main = fight((below(.5), change(fury=True)))
        assert main.elite_weaken() == 'left' and main.lowest > .4 and main.runs[-1] is None

    def test_her_hp_in_its_rage(self, fight):
        main = fight((below(.5), change(fury=True)))
        main.events.append((lambda fight: len(fight.runs) > 5, change(hp=.3)))
        assert main.elite_weaken() == 'weak' and len(main.runs) < 15

    @pytest.mark.parametrize('tough', [.24, .31])
    def test_near_its_break_one_at_a_time(self, fight, tough):
        """No act of four begins there, and one that comes there ends. The bar goes down by 2 % a strike"""
        main = fight((below(.97), change(tough=tough)))
        main.breaks = 0.
        main.elite_weaken()
        acts = [[main.sent[0]]]
        for tap in main.sent[1:]:
            acts[-1].append(tap) if tap[0] - acts[-1][-1][0] < 1.2 else acts.append([tap])
        assert max(map(len, acts)) == STRIKES
        assert not [tap for act in acts for tap in act[1:] if tap[1] <= .25]
        assert [act for act in acts if len(act) == 1 and act[0][1] <= .25 and act[0][2] > .5]

    def test_it_heals_as_fast(self, fight):
        """Without a limit of the player too"""
        main = fight()
        main._special_limit = None

        def heal(fight):
            fight.life = .8
            fight.events.append((below(.7), heal))

        main.events.append((below(.7), heal))
        assert main.elite_weaken() == 'left' and main.clock.perf_counter() < 2000

    def test_the_scheduler_stops(self, fight):
        main = fight((below(.7), change(stopped='stopped')))
        assert main.elite_weaken() == 'stopped' and main.lowest > .5

    def test_no_tap_is_lost(self, fight):
        """A strike lasts 0.6 s, what is tapped meanwhile does not count"""
        main = fight()
        main.elite_weaken()
        assert len(main.struck) == len(main.sent)
        main = fight()
        main.deaf = .8
        assert main.elite_weaken() in ('caught', 'hard', 'left', 'unsure') and main.lowest > .2

    def test_star_link_never_agrees(self, fight):
        """血量过高 whatever its HP: five strikes at the hidden end of the bar, none below it"""
        main = fight(one=(.003, .004), last=(.009, .012))
        main.catch_at = 0.
        assert main.elite_weaken() == 'zero' and EXTRAS < len(main.zeros) < EXTRAS + 3 and main.lowest > .27

    def test_zero_without_the_words(self, fight):
        """0 % for another reason at a hidden end of the bar: no strike more"""
        main = fight(cards=['zero_rate'])
        main.catch_at = 1.
        assert main.elite_weaken() == 'zero' and len(main.thrown) == 2
        assert main._elite.extras == 0

    def test_back_to_its_place(self, fight):
        """Knocked away from it she walks back"""
        main = fight((below(.7), change(at=(60., 308.))))
        goto, back = main.goto, []

        def walk(*waypoints):
            if main.struck:
                back.append(waypoints[0].threshold)
                main.at = ELITE.position
            return goto(*waypoints)

        main.goto = walk
        assert main.elite_weaken() == 'caught' and back == [6.]

    @pytest.mark.parametrize('seed', range(12))
    def test_a_team_three_times_as_strong(self, fight, seed):
        main = fight(seed=seed, one=(.018, .033), last=(.12, .14), crit=2.)
        assert main.elite_weaken() in ('caught', 'hard') and main.lowest > 0

    @pytest.mark.parametrize('seed', range(6))
    def test_a_strike_takes_a_quarter(self, fight, seed):
        main = fight(seed=seed, one=(.2, .25), last=(.3, .35))
        main.elite_weaken()
        assert main.lowest > 0

    def test_a_strike_out_of_nowhere(self, fight):
        """12 % at once: the last act"""
        main = fight((lambda fight: fight.life < .8 and fight.due, lambda fight: fight.due.append((0., .12))))
        assert main.elite_weaken() == 'hard' and main.lowest > .55 and not main.thrown and not main.fights

    @pytest.mark.parametrize('what, result', [
        ({'name': '蓝羽西格尼'}, 'unsure'), ({'name': ''}, 'unsure'), ({'own': 'out'}, 'unsure'),
        ({'own': ''}, 'unsure'), ({'slot': 1}, 'unsure'), ({'plates': [PLATE]}, 'unsure'),
        ({'others': [SimpleNamespace(x=600, y=300)]}, 'unsure'), ({'at': (60., 308.)}, 'unsure'),
        ({'hp': .2}, 'weak'), ({'shown': False}, 'no_bar')])
    def test_something_is_not_as_it_should_be(self, fight, what, result):
        main = fight((below(.7), change(**what)))
        assert main.elite_weaken() == result and not main.thrown and main.lowest > .5
        # What is looked at each time stops the next strike
        assert not [row for row in main.struck if row[2] == 'out' or row[3] == 1 or row[4] == '蓝羽西格尼']

    @pytest.mark.parametrize('what', [
        {'own': ''}, {'plates': [PLATE]}, {'others': [SimpleNamespace(x=600, y=300)]}, {'shown': False},
        {'at': (60., 308.)}, {'name': '蓝羽'}])
    def test_only_for_a_moment(self, fight, what):
        main = fight()
        before = {name: getattr(main, name) for name in what}

        def come(fight):
            change(**what)(fight)
            end = fight.clock.perf_counter() + 2.
            fight.events.append((lambda fight: fight.clock.perf_counter() > end, change(**before)))

        main.events.append((below(.7), come))
        assert main.elite_weaken() == 'caught'

    @pytest.mark.parametrize('seconds, result', [(6., 'caught'), (90., 'unsure')])
    def test_the_picture_is_late(self, fight, seconds, result):
        """No strike by its HP of 7 s ago, and no HP of before the strike taken for the one after it"""
        main, late = fight(), []
        press, bar = main.pressed, main.bar

        def pressed(button):
            assert button != FIGHT_ATTACK or not main.device.image_late, 'a strike by a late picture'
            press(button)

        def come(fight):
            fight.device.image_late, end = 7., fight.clock.perf_counter() + seconds
            late.append(bar())
            fight.events.append((lambda fight: fight.clock.perf_counter() > end,
                                 lambda fight: setattr(fight.device, 'image_late', 0.)))
        main.pressed = pressed
        # The bar stands still on the late pictures, whatever has landed since
        main.bar = lambda: late[-1] if main.device.image_late else bar()
        main.events.append((lambda fight: fight.life < .7 and fight.due, come))
        assert main.elite_weaken() == result and main.lowest > .2

    def test_a_special_one_beside_it(self, fight):
        main = fight((below(.7), change(plates=[PLATE], plate='异色木兜兜')))
        assert main.elite_weaken() == 'unsure' and not main.thrown and main.lowest > .5

    @pytest.mark.parametrize('name', ['field_elite', 'hp_blue', 'windup_fire_burst'])
    def test_its_own_level_is_no_plate(self, fight, monkeypatch, name):
        """The 「Lv.64」 beside its HP bar was read as the plate of another kibo in every second look (12-26)"""
        main = fight()
        monkeypatch.setattr(elite_weaken, 'boss_bar', boss_bar)
        main.device.image = cv2.cvtColor(cv2.imread(f'collection/combat/{name}.webp'), cv2.COLOR_BGR2RGB)
        own, = [plate for plate in kibo_level_plates(main.device.image) if main.is_elite_level(plate)]
        assert FieldCombat.field_plates_shown(main) == []
        # One with an icon there, one elsewhere, and a level there without a bar: another kibo
        assert not main.is_elite_level(SimpleNamespace(icon=own.icon, level=False))
        assert not main.is_elite_level(SimpleNamespace(icon=(own.icon[0], own.icon[1] + 20), level=True))
        main.plates = [own, PLATE]
        main._elite = elite_weaken.EliteFight(EliteHits(.3), slot=2)
        main.elite_look_plates()
        assert main._elite.plates == [PLATE]
        main.device.image = np.zeros((720, 1280, 3), np.uint8)
        assert not main.is_elite_level(own)

    def test_a_break_that_does_not_end(self, fight):
        main = fight(seed=2, one=(.02, .03), last=(.041, .047))
        main.breaks, main.tough = 999., .1
        assert main.elite_weaken() in ('caught', 'hard') and main.lowest > .15

    def test_no_member_read(self, fight):
        main = fight()
        main.slot = None
        assert main.elite_weaken() == 'unsure' and not main.struck

    def test_no_strike_reaches_it(self, fight):
        main = fight()
        main.reach = False
        assert main.elite_weaken() == 'unsure' and (0, -80) in main.steps and main.stage <= MISSES

    def test_its_hp_comes_back(self, fight):
        """Above the mark while the cards fly: hit once more, not a third time"""
        main = fight(cards=['escaped', 'caught'])
        main.events.append((lambda fight: len(fight.thrown) == 1, change(life=.4)))
        assert main.elite_weaken() == 'caught' and len(main.thrown) == 2 and max(main.thrown) <= .3
        main = fight(cards=['escaped'])
        main.events += [(lambda fight, n=n: len(fight.thrown) == n, change(life=.4)) for n in (1, 2)]
        assert main.elite_weaken() == 'unsure' and len(main.thrown) == 2 and len(main.zeros) <= EXTRAS * 2

    def test_cards(self, fight):
        main = fight(cards=['zero_rate'])
        assert main.elite_weaken() == 'zero' and len(main.thrown) == 2
        main = fight(cards=['escaped'])
        assert main.elite_weaken() == 'limit' and len(main.thrown) == main.config.SpecialKibo.CatchCards
        main = fight(cards=['no_card'])
        assert main.elite_weaken() == 'no_card'

    def test_numbers(self):
        assert FLOOR > PAST * 10
