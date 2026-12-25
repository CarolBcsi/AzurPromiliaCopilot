"""
What is done for a step of 入门训练 try after try, and once its count is full (tasks/combat/objective.py)
"""
from types import SimpleNamespace

import pytest

from tasks.combat import objective as module
from tasks.combat.objective import (AFTER_VARY, CHAIN_FULL, CHAIN_SHOTS, FULL_WAIT, GOAL_MISSED, HOLD_KEEP,
                                    MOVE_EVERY, OBJECTIVE_READ_CALM, OBJECTIVE_READ_GOALS, OBJECTIVE_READ_REACT,
                                    REACT_LOST, REACT_MEET, REFLECT_WAITS, Objective, ObjectiveFight,
                                    match_objective, match_objective_cut, objective_action)
from tasks.combat.wind_up import RING_SCORE, RING_SCORE_LESSON

AMMO = '施放星鸣技造成超限伤害后，可填充弹药'
SHOTS = '连按或长按攻击键，施放整套强化普攻连段'
HOLD_THIRD = '施放普攻第三段时，长按攻击键并保持，施放重击第二型'


class Lesson:
    """A step on screen, a look a second, and the touches of a fight as (second, name, number)"""
    def __init__(self, monkeypatch):
        self.now, self.sent = 0., []
        monkeypatch.setattr(module, 'time', SimpleNamespace(time=lambda: 1000. + self.now))
        self.fight = fight = ObjectiveFight()
        fight.objective_reset()
        for name, number in (('chain', 'taps'), ('heavy', 'after'), ('charge', 'after'), ('skill', ''),
                             ('ultimate', ''), ('switch', '')):
            monkeypatch.setattr(fight, f'tech_{name}', self.touch(name, number), raising=False)
        monkeypatch.setattr(fight, 'control_release', lambda: None, raising=False)
        monkeypatch.setattr(fight, 'is_ultimate_ready', lambda: True, raising=False)
        monkeypatch.setattr(fight, 'objective_update', self.read, raising=False)

    def read(self):
        """The line on screen is read on every look"""
        self.fight._objective_read_at = 1000. + self.now
        return self.fight.objective

    def touch(self, name, number):
        return lambda **kwargs: self.sent.append((self.now, name, kwargs.get(number, 0)))

    def show(self, text, done=0, total=1):
        """As objective_update() does it for a step or a count that is new"""
        self.fight.objective = Objective(text, done, total, match_objective(f'{text} {done}/{total}'))
        self.fight._objective_moves, self.fight._objective_tries = {}, 0
        self.fight._objective_full_at = None

    def play(self, seconds):
        start = len(self.sent)
        moves = []
        for _ in range(seconds):
            moves.append(self.fight.objective_step())
            self.now += 1
        return moves, [touch[1:] for touch in self.sent[start:]]


@pytest.fixture
def lesson(monkeypatch):
    return Lesson(monkeypatch)


class TestMoves:
    def test_ammunition(self, lesson):
        # The heavy attack gives the mark that the skill uses up
        lesson.show(AMMO)
        assert lesson.play(1)[1] == [('heavy', 0), ('skill', 0)]

    def test_ammunition_of_the_ultimate(self, lesson):
        lesson.show('施放星决技造成超限伤害后，可填充弹药')
        assert lesson.play(1)[1] == [('heavy', 0), ('ultimate', 0)]
        # not before it is ready, she fights until then
        lesson.fight.is_ultimate_ready = lambda: False
        lesson.now += 60
        lesson.show('施放星决技造成超限伤害后，可填充弹药')
        assert lesson.play(1) == ([''], [])

    def test_the_mark_is_left_to_the_ultimate(self, lesson):
        # The skill of the fight used it up after nine of ten ultimates, 2 min for one step (live 12-26)
        lesson.show('施放星决技造成超限伤害后，可填充弹药')
        moves, touches = lesson.play(30)
        assert '' not in moves
        assert [k for k, touch in enumerate(moves) if touch == 'heavy'] == [0, 11, 22]
        assert set(touches) == {('heavy', 0), ('ultimate', 0), ('chain', 1)}
        assert touches[:2] == [('heavy', 0), ('ultimate', 0)] and touches.count(('chain', 1)) >= 10

    def test_a_long_move_is_read_before_the_next(self, monkeypatch, lesson):
        # A hold of 5 s is longer than the pause between two tries: nothing is sent until its count is read, and no
        # attack of the fight in between is taken for the first one of the next chain
        lesson.show(HOLD_THIRD)
        fight, hold = lesson.fight, lesson.fight.tech_heavy

        def heavy(**kwargs):
            hold(**kwargs)
            lesson.now += 6

        monkeypatch.setattr(fight, 'tech_heavy', heavy)
        monkeypatch.setattr(fight, 'objective_update', lambda: fight.objective)
        lesson.now = 10.
        moves, touches = lesson.play(3)
        assert moves == ['heavy', 'wait', 'heavy'] and len(touches) == 2

    def test_one_shot(self, lesson):
        lesson.show('按攻击键，施放1次强化普攻')
        assert lesson.play(1)[1] == [('chain', CHAIN_FULL)]

    def test_shots(self, lesson):
        # Its rounds are there the first time, the tries after it fill them first
        lesson.show(SHOTS)
        chain, refill = ('chain', CHAIN_SHOTS), [('heavy', 0), ('skill', 0)]
        assert lesson.play(2 * int(MOVE_EVERY['chain']) + 1)[1] == [chain, *refill, chain, *refill, chain]

    def test_third_attack_held(self, lesson, monkeypatch):
        held = []
        monkeypatch.setattr(lesson.fight, 'tech_heavy', lambda after, hold_ms: held.append((after, hold_ms)))
        lesson.show(HOLD_THIRD)
        lesson.play(60)
        assert held[:len(AFTER_VARY)] == [(3 + vary, HOLD_KEEP) for vary in AFTER_VARY]
        assert held[0] == held[2] == (3, HOLD_KEEP) and {after for after, _ in held} == {2, 3, 4}

    def test_a_count_starts_the_tries_again(self, lesson):
        lesson.show(HOLD_THIRD, 0, 2)
        lesson.play(9)
        lesson.show(HOLD_THIRD, 1, 2)
        assert lesson.play(1)[1] == [('heavy', 3)]

    def test_first_attack_stays_one(self, lesson):
        lesson.show('施放普攻第一段后，长按攻击键施放重击')
        assert {after for _, after in lesson.play(60)[1]} == {1, 2}


class TestGoals:
    """A step with a second goal below the first one (红宝石, live 12-25), its lines as they were read"""
    HEAVY = ('施放重击后填充弹药{}', '按攻击键,施放1次强化普攻{}', '重新观看引导')
    REFILL = ('施放星鸣技造成超限伤害后,可填充弹药', '{}', '连按或长按攻击键,施放整套强化普攻连', '段{}',
              '重新观看引导')

    @pytest.fixture
    def read(self, monkeypatch):
        lines, now = [], [0.]
        monkeypatch.setattr(module, 'time', SimpleNamespace(time=lambda: 1000. + now[0]))
        monkeypatch.setattr(module.OCR_OBJECTIVE, 'ocr_single_line', lambda image: lines[0])
        monkeypatch.setattr(module.OCR_OBJECTIVE_NEXT, 'ocr_single_line', lambda image: lines[1])
        monkeypatch.setattr(module.OCR_OBJECTIVE_ALL, 'detect_and_ocr', lambda image: [
            SimpleNamespace(box=(24, 110 + 23 * i, 300, 132 + 23 * i), ocr_text=line)
            for i, line in enumerate(lines)])
        fight = ObjectiveFight()
        fight.device = SimpleNamespace(image=None)
        fight.steps = []
        monkeypatch.setattr(fight, 'match_white', lambda asset: True, raising=False)
        monkeypatch.setattr(fight, 'objective_advanced', lambda: fight.steps.append(str(fight.objective)))
        fight.objective_reset()

        def read(step, *counts):
            counts = iter(counts)
            lines[:] = [line.format(next(counts)) if '{}' in line else line for line in step]
            now[0] += 7
            found = fight.objective_update()
            return found.keyword.key.rsplit('_')[-1], found.done, found.total

        def show(*shown):
            lines[:] = shown
            now[0] += 7
            fight.objective_update()

        read.fight, read.lines, read.now = fight, show, now
        return read

    def test_both_steps(self, read):
        assert read(self.HEAVY, '0/1', '0/1') == ('62', 0, 1)
        assert read(self.HEAVY, '1/1', '0/1') == ('63', 0, 1)
        assert read(self.HEAVY, '1/1', '1/1') == ('63', 1, 1)
        assert read(self.REFILL, '0/1', '0/1') == ('138', 0, 1)
        assert read(self.REFILL, '1/1', '0/1') == ('139', 0, 1)
        assert objective_action(read.fight.objective.words).hold == CHAIN_SHOTS
        assert read(self.REFILL, '1/1', '1/1') == ('139', 1, 1)
        # each of them got the lesson on
        assert len(read.fight.steps) == 6
        assert read(['使用传送阵,继续前进', ''])[0] == '19'

    @pytest.mark.parametrize('top', ['171', '11', '1/1', 'UI1', ''])
    def test_first_counter_spoilt(self, read, top):
        assert read(self.REFILL, '1/1', '0/1') == ('139', 0, 1)
        for _ in range(3):
            assert read(self.REFILL, top, '0/1') == ('139', 0, 1)
        assert objective_action(read.fight.objective.words).move == 'chain'
        assert len(read.fight.steps) == 1

    def test_first_goal_misread(self, read):
        # its words are no row then, they stand before those of the second one (a privacy mask over them, 12-25)
        assert read(self.REFILL, '1/1', '0/1') == ('139', 0, 1)
        assert read(('很伤害后,可填充弹药', *self.REFILL[1:]), '171', '0/1') == ('139', 0, 1)
        assert objective_action(read.fight.objective.words).move == 'chain'

    def test_nothing_below(self, read):
        assert read(self.REFILL[:2], '1/1') == ('138', 1, 1)
        assert read(self.REFILL[:2], '1/1') == ('138', 1, 1)

    def test_full_when_first_read(self, read):
        # the step before it is over, its move is not done again
        assert read(self.HEAVY[1:], '0/1') == ('63', 0, 1)
        assert read(self.REFILL[:2], '1/1') == ('138', 1, 1)

    def test_step_that_is_no_row(self, read):
        # without a counter it has to be a row to be a goal, its words tell the move all the same
        assert read(self.REFILL, '1/1', '1/1') == ('139', 1, 1)
        read.lines('使用传送阵,继续前迸', '')
        assert objective_action(read.fight.objective.words).move == 'walk'
        read.lines('进入指定位置,完成教桯', '')
        assert '进入指定位置' in read.fight.objective.words

    @pytest.mark.parametrize('count', ['0/1', '01'])
    def test_first_goal_not_full_after_all(self, read, count):
        assert read(self.REFILL[:2], '1/1') == ('138', 1, 1)
        assert read(self.REFILL[:2], count)[0] == '138' and not read.fight.objective.full
        assert objective_action(read.fight.objective.words).move == 'heavy'

    def test_second_goal_missed(self, read):
        assert read(self.REFILL, '1/1', '0/1') == ('139', 0, 1)
        read.fight._objective_tries = 1
        for _ in range(GOAL_MISSED):
            assert read(self.REFILL[:2], '1/1') == ('139', 0, 1)
        assert read(self.REFILL, '1/1', '0/1') == ('139', 0, 1)
        # its tries go on
        assert read.fight._objective_tries == 1
        for _ in range(GOAL_MISSED + 1):
            found = read(self.REFILL[:2], '1/1')
        assert found == ('138', 1, 1)

    def test_no_goal_right_after_the_first(self, read, monkeypatch):
        # the move that is done is not done again
        assert read(self.REFILL, '0/1', '0/1') == ('138', 0, 1)
        monkeypatch.setattr(module, 'read_goals', lambda image: [])
        assert read(self.REFILL, '1/1', '0/1') == ('138', 1, 1)

    def test_read_every(self, read, monkeypatch):
        reads, goals = [], module.read_goals
        monkeypatch.setattr(module, 'read_goals', lambda image: reads.append(read.now[0]) or goals(image))
        read(self.REFILL, '1/1', '0/1')
        for _ in range(6):
            read.now[0] += 1
            read.fight.objective_update()
        assert [at - reads[0] for at in reads] == [0, 3, 6]

    def test_nothing_read(self, read):
        # the page of a guide card over it
        assert read(self.REFILL, '1/1', '0/1') == ('139', 0, 1)
        assert read(['', '']) == ('139', 0, 1)


class TestReactFirst:
    @pytest.mark.parametrize('text, taps', [('敌人攻击时，在恰当的时机进行闪避，触发完美闪避', []),
                                            ('触发完美闪避后，按攻击键进行极限反击', [('chain', 3)])])
    def test_wind_up_on_the_frame(self, lesson, monkeypatch, text, taps):
        # the goal is not read while a wind-up is on the frame
        monkeypatch.setattr(lesson.fight, 'tech_react', lambda mode, **kwargs: 'evade' if mode == 'dodge' else '')
        monkeypatch.setattr(lesson.fight, 'objective_update', lambda: pytest.fail('read'))
        lesson.show(text)
        assert lesson.play(1) == (['evade'], taps)


class Enemy:
    """Dodge / parry steps against an enemy that winds up at these seconds, a read of the goal takes one"""
    def __init__(self, monkeypatch, text, attacks, total=1, counted=lambda sent: False, weak=False):
        self.now, self.sent, self.reads, self.fought = 0., [], [], []
        self.attacks, self.done = list(attacks), 0
        row = match_objective(f'{text} 0/{total}')
        monkeypatch.setattr(module, 'time', SimpleNamespace(time=lambda: 1000. + self.now))
        self.fight = fight = ObjectiveFight()

        def react(mode, after=0, least=1.):
            hit = [at for at in self.attacks if abs(at - self.now) < .3]
            if weak and least == RING_SCORE:
                return ''
            if not hit or fight._tech_ring_at is not None and 1000 + self.now - fight._tech_ring_at < 1:
                return ''
            assert mode == 'parry'
            assert least == (RING_SCORE if 1000 + self.now < fight._objective_meet else RING_SCORE_LESSON)
            fight._tech_ring_at = 1000. + self.now
            self.sent.append((hit[0], after))
            self.done += counted(self.sent)
            return 'counter'

        def window(mode, seconds, **kwargs):
            end = self.now + seconds
            while self.now < end:
                self.now += .25
                if react(mode, **kwargs):
                    return 'counter'
            return ''

        def read(image):
            self.reads.append(self.now)
            self.now += 1
            return Objective(text, self.done, total, row, f'{self.done}/{total}')

        monkeypatch.setattr(module, 'read_objective', read)
        for name, move in (('tech_react', react), ('tech_react_window', window), ('match_white', lambda asset: True),
                           ('tech_chain', lambda taps: None), ('objective_advanced', lambda: None)):
            monkeypatch.setattr(fight, name, move, raising=False)
        fight.device = SimpleNamespace(image=None)
        fight.objective_reset()

    def play(self, until):
        while self.now < until:
            if not self.fight.objective_step():
                self.fought.append(self.now)
            self.now += .25


class TestParry:
    PARRY = '敌人攻击时，在恰当的时机进行防御，触发完美招架'
    TWICE = '敌人攻击时，在恰当的时机进行防御，触发连续完美招架'
    REFLECT = '在敌人的攻击即将命中时进行防御，触发完美招架反弹攻击'

    @pytest.mark.parametrize('text, attacks', [
        (PARRY, range(5, 200, 8)),
        (PARRY, range(5, 200, 7)),
        # two strikes in a row
        (TWICE, sorted([*range(5, 200, 10), *(at + 2.06 for at in range(5, 200, 10))])),
    ])
    def test_no_attack_is_lost_to_a_read(self, monkeypatch, text, attacks):
        enemy = Enemy(monkeypatch, text, attacks, total=99, counted=lambda sent: True)
        enemy.play(195)
        assert [at for at, _ in enemy.sent if at < 190] == [at for at in attacks if at < 190]
        assert {after for _, after in enemy.sent} == {0} and not enemy.fought
        # The count is read after each of them
        assert len(enemy.reads) >= 195 // 10

    def test_reflect_waits(self, monkeypatch):
        # Counted with the second wait: it stays until one is not counted
        none, wait = REFLECT_WAITS
        enemy = Enemy(monkeypatch, self.REFLECT, range(5, 60, 8), total=3,
                      counted=lambda sent: sent[-1][1] == wait and len(sent) < 4)
        enemy.play(48)
        assert [after for _, after in enemy.sent] == [none, wait, wait, wait, none, wait]
        assert enemy.fight.objective.done == 2

    @pytest.mark.parametrize('attacks, weak', [(range(5, 200, 8), False), ([k / 4 for k in range(800)], True)])
    def test_moves_that_are_not_counted(self, monkeypatch, attacks, weak):
        # Too late each time, or a flash that is no wind-up on every look: she fights now and then
        enemy = Enemy(monkeypatch, self.PARRY, attacks, weak=weak)
        enemy.play(100)
        assert len(enemy.sent) >= 10
        breaks = [at for at, before in zip(enemy.fought, [-99, *enemy.fought]) if at - before > 5]
        assert len(breaks) >= 2 and breaks[0] >= REACT_LOST
        assert len(enemy.fought) >= len(breaks) * 2 / .25

    def test_no_attack_comes(self, monkeypatch):
        enemy = Enemy(monkeypatch, self.REFLECT, [])
        enemy.play((REACT_LOST - 1) * 8)
        assert not enemy.fought
        enemy.play(40)
        first = enemy.fought[:]
        assert first and first[-1] - first[0] <= REACT_MEET + 1
        # The next one after as many windows again
        enemy.play(60)
        second = enemy.fought[len(first):]
        assert second and second[0] - first[-1] >= REACT_LOST * 8


class TestFull:
    @pytest.mark.parametrize('text', [AMMO, SHOTS, HOLD_THIRD, '施放星决技1次，获得护盾', '切换角色，施放入场型星携技'])
    def test_waits_then_attacks(self, lesson, text):
        lesson.show(text, 1, 1)
        moves, touches = lesson.play(int(FULL_WAIT))
        assert set(moves) == {'wait'} and not touches
        # An attack chain now and then, never the move itself again
        moves, touches = lesson.play(60)
        assert set(touches) == {('chain', CHAIN_FULL)}
        assert len(touches) == 60 / MOVE_EVERY['full']

    @pytest.mark.parametrize('done, every', [(0, OBJECTIVE_READ_REACT), (1, 1)])
    def test_read_again(self, monkeypatch, done, every):
        # A dodge step is read seldom while it waits for a wind-up, a full one each second: 闪避反制's three full steps
        # were on screen for all the time between two reads (logs of 12-17 to 12-25)
        now, reads = [0.], []
        monkeypatch.setattr(module, 'time', SimpleNamespace(time=lambda: 1000. + now[0]))
        text = '敌人攻击时，在恰当的时机进行闪避，触发完美闪避'

        def read(image):
            reads.append(now[0])
            return Objective(text, done, 1, match_objective(f'{text} 0/1'), f'{done}/1')

        monkeypatch.setattr(module, 'read_objective', read)
        monkeypatch.setattr(module, 'read_goals', lambda image: [read(image)])
        fight = ObjectiveFight()
        fight.device = SimpleNamespace(image=None)
        monkeypatch.setattr(fight, 'match_white', lambda asset: True, raising=False)
        monkeypatch.setattr(fight, 'objective_advanced', lambda: None)
        fight.objective_reset()
        while now[0] < 25:
            fight.objective_update()
            now[0] += 1
        assert sorted(set(reads)) == list(range(0, 25, int(every)))

    def test_not_full(self, lesson):
        lesson.show(AMMO, 1, 2)
        assert lesson.play(1)[1]
        # no counter was read
        lesson.show(AMMO, 0, 0)
        assert lesson.play(1)[1]

    def test_a_fight_goes_on(self, lesson):
        # The waves of a fight are no move, it is fought to its end
        lesson.show('击败敌人波次', 2, 2)
        assert lesson.play(3) == (['', '', ''], [])


class TestReads:
    """A read of the goal takes 0.5 to 2 s: 137 s of a lesson of 4.4 min (live 12-26)"""
    @pytest.mark.parametrize('text, every', [('使用传送阵，继续前进', OBJECTIVE_READ_CALM),
                                             ('用新的武器击败当前敌人', OBJECTIVE_READ_CALM),
                                             ('施放星决技1次，获得护盾', OBJECTIVE_READ_GOALS)])
    def test_without_a_move(self, monkeypatch, text, every):
        now, reads = [0.], []
        monkeypatch.setattr(module, 'time', SimpleNamespace(time=lambda: 1000. + now[0]))
        monkeypatch.setattr(module, 'read_objective',
                            lambda image: reads.append(now[0]) or Objective(text, 0, 0, match_objective(text)))
        fight = ObjectiveFight()
        fight.device = SimpleNamespace(image=None)
        monkeypatch.setattr(fight, 'match_white', lambda asset: True, raising=False)
        monkeypatch.setattr(fight, 'objective_advanced', lambda: None)
        fight.objective_reset()
        while now[0] < 24:
            fight.objective_update()
            now[0] += .5
        assert reads == [k * every for k in range(int(24 / every))]
        # Once a second after a move
        now[0] = 30.
        fight._objective_read_at, fight._objective_moved_at = 1029., 1029.5
        fight.objective_update()
        assert len(reads) == int(24 / every)
        now[0] = 30.5
        fight.objective_update()
        assert reads[-1] == 30.5

    @pytest.mark.parametrize('line, more', [('使用传送阵,继续前进', 0), ('进入指定位置,完成教程', 0), ('击败当前敌', 1),
                                            ('施放普攻第三段时,长按攻击键并保持,', 1)])
    def test_the_second_line(self, monkeypatch, line, more):
        # Of a whole row without a counter nothing is in the second line
        reads = []
        monkeypatch.setattr(module, 'OCR_OBJECTIVE', SimpleNamespace(ocr_single_line=lambda image: line))
        monkeypatch.setattr(module, 'OCR_OBJECTIVE_NEXT', SimpleNamespace(
            ocr_single_line=lambda image: reads.append(1) or ''))
        assert module.read_objective(None).text and len(reads) == more


class TestSteps:
    def test_a_row_the_table_does_not_have(self):
        # it differs from a row in its last words only
        assert match_objective_cut('施放普攻第三段时，长按攻击键并保持，施放重击第二型').key == 'dungeon_show_70'
        assert match_objective_cut('施放普攻第三段时，长按攻击键并保持，施放重击第三型') is None
        assert match_objective_cut('敌人攻击时，在恰当的时机进行闪避，触Lv.20').key == 'dungeon_show_149'

    @pytest.mark.parametrize('one, other, same', [
        # lines that are not in the table
        ('用新的武器击败第1波敌人', '用新的武器击败第2波敌人', False),
        ('用新的武器施放普攻第二段', '用新的武器施放普攻第三段', False),
        ('用新的武器击败第1波敌人', '用新的武器击败第1波故人', True),
        # an enemy's number read into the line (live 12-18)
        ('用新的武器击败所有的敌人', '用新的武器击败32所有的敌人', True),
        # 二 read as 工 (live 12-18)
        ('用新的武器施放重击第二型', '用新的武器施放重击第工型', True),
    ])
    def test_same_step(self, one, other, same):
        assert Objective(one).same_step(Objective(other)) is same
        assert Objective(other).same_step(Objective(one)) is same
