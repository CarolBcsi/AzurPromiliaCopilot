"""
The wind-up of an enemy's attack by its shape (tasks/combat/wind_up.py), on frames of lessons, 日渡尘影, 危机讨伐 and
the field; outside of WIND_UP_AREA they are black.
"""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from tasks.combat import controller, technique
from tasks.combat import wind_up as wind_up_module
from tasks.combat.field import FIGHT_COUNTER, FIGHT_EVADE
from tasks.combat.technique import PARRY_AFTER_MS, CombatTechnique
from tasks.combat.wind_up import (NO_WIND_UP, RING_SCORE, RING_SCORE_LESSON, RING_SMALL, Ring, WindUp, shrinking,
                                  wind_up)


def frame(name):
    return cv2.cvtColor(cv2.imread(f'collection/combat/{name}.webp'), cv2.COLOR_BGR2RGB)


class TestWindUp:
    @pytest.mark.parametrize('name, stage', [
        # 闪避反制's wolf (12-17): its ring, its cross, the cross fading 0.24 s after the ring
        ('windup_ring', 'ring'), ('windup_cross', 'cross'), ('windup_cross_faded', 'cross'),
        # 日渡尘影 (12-18), a purer red: a kibo of a wave, 炎鬃霸主 with a large ring, then its cross
        ('windup_ring_abyss', 'ring'), ('windup_ring_abyss_boss', 'far'), ('windup_cross_abyss', 'cross'),
        # 危机讨伐 10402 (12-24), the hit came; a boss of the field above red tiles (12-21)
        ('windup_cross_10402', 'cross'), ('windup_ring_field', 'ring'),
        # 10402 (12-25): a cross that leans with the view, half a ring behind the buttons on the right, then smaller
        ('windup_cross_lean', 'cross'), ('windup_far_right', 'far'), ('windup_ring_right', 'ring'),
        # A cross that fades, a large ring cut off above
        ('combo_dungeon', 'cross'), ('windup_far', 'far'),
    ])
    def test_red(self, name, stage):
        found = wind_up(frame(name))
        assert found.stage == stage
        assert (found.radius > RING_SMALL) == (stage == 'far') and (found.radius == 0) == (stage == 'cross')
        assert not wind_up(frame(name), color='gold').stage

    @pytest.mark.parametrize('name, stage', [
        # The parry step of 闪避反制 (12-18): a large ring, a small one and the cross in their glow
        ('windup_gold_far', 'far'), ('windup_gold_ring', 'ring'), ('windup_gold_cross', 'cross'),
    ])
    def test_gold(self, name, stage):
        assert wind_up(frame(name), color='gold').stage == stage
        assert not wind_up(frame(name)).stage

    @pytest.mark.parametrize('name', [
        # 炎鬃霸主's orange fur, fire skills, a golden circle of 星结合击 in fire and by itself, the marks over a boss
        # (闹脾气, its skill 陨冰领域)
        'windup_fire_fur', 'windup_fire_fur2', 'windup_fire_burst', 'windup_none_fire', 'windup_none_joint',
        'windup_none_mark', 'windup_none_sign',
        'lunge_before', 'lunge', 'boss_bars', 'enemy_mobs', 'field_elite', 'field_aura', 'manual_wave',
        'manual_weapon_combo', 'abyss_v_ready', 'abyss_v_cooling', 'abyss_v_wave2', 'hp_blue',
    ])
    def test_none(self, name):
        assert wind_up(frame(name)) == WindUp()

    def test_half_of_a_ring_is_enough(self):
        # The lower half of a ring is behind the ground; a line alone, a bar or a red disc is none
        def draw(paint):
            image = np.full((720, 1280, 3), (70, 120, 60), np.uint8)
            paint(image)
            return wind_up(image)

        red = (255, 80, 60)
        assert draw(lambda x: cv2.ellipse(x, (600, 350), (130, 130), 0, 160, 380, red, 4)).stage == 'ring'
        assert draw(lambda x: cv2.ellipse(x, (600, 380), (260, 260), 0, 160, 380, red, 4)).stage == 'far'
        assert not draw(lambda x: cv2.circle(x, (600, 350), 130, red, -1)).stage
        # the emblem of a boss's skill at its place, an enemy just below it and one behind it
        assert not draw(lambda x: cv2.circle(x, (640, 172), 100, red, 4)).stage
        assert draw(lambda x: cv2.circle(x, (640, 206), 100, red, 4)).stage == 'ring'
        assert draw(lambda x: cv2.ellipse(x, (640, 172), (240, 240), 0, 0, 180, red, 4)).stage == 'far'
        assert not draw(lambda x: cv2.line(x, (200, 300), (900, 300), red, 4)).stage
        assert not draw(lambda x: cv2.rectangle(x, (400, 140), (800, 150), red, -1)).stage
        lines = ((200, 300), (900, 310)), ((500, 100), (500, 600))
        cross = draw(lambda x: [cv2.line(x, *line, red, 4) for line in lines])
        assert cross == WindUp('cross') and cross.lead_ms == 0

    def test_lead(self):
        assert WindUp('ring', RING_SMALL).lead_ms == WindUp('cross').lead_ms == WindUp().lead_ms == 0
        assert WindUp('far', RING_SMALL + 80).lead_ms == 100

    @pytest.mark.parametrize('found, after, old, wait', [
        # The time a frame is old is over already, a computer with much to do needs 0.2 s for it
        (WindUp('far', RING_SMALL + 80), 0, None, 100), (WindUp('far', RING_SMALL + 80), 0, .06, 40),
        (WindUp('far', RING_SMALL + 80), 100, .06, 140), (WindUp('far', RING_SMALL + 80), 100, .5, 0),
        (WindUp('ring', RING_SMALL), 100, .2, 0), (WindUp('cross'), 400, .2, 200),
        # a clock that was put back
        (WindUp('cross'), 100, -5, 100),
    ])
    def test_wait_from_the_frame(self, monkeypatch, found, after, old, wait):
        monkeypatch.setattr(wind_up_module, 'time', SimpleNamespace(time=lambda: 1000.))
        assert found.wait_ms(None if old is None else 1000. - old, after=after) == wait

    def test_line_of_a_lesson(self):
        # A ring half behind the ground on yellow grass: 0.204 and 0.161 in one attack (live 12-25)
        image = np.full((720, 1280, 3), (70, 120, 60), np.uint8)
        for x in range(80, 1180, 60):
            cv2.line(image, (x, 560), (x + 30, 600), (255, 80, 60), 3)
        cv2.ellipse(image, (600, 350), (130, 130), 0, 180, 360, (255, 80, 60), 4)
        assert not wind_up(image).stage
        found = wind_up(image, least=RING_SCORE_LESSON)
        assert found.stage == 'ring' and RING_SCORE_LESSON <= found.score < RING_SCORE

    @pytest.mark.parametrize('looks, answered', [
        # a sign on the screen: two dodges for nothing, then none until it was away for 2 s
        ([(0, 100), (1, 104), (2.1, 100), (3, 96), (3.2, 0), (4.5, 100), (6.6, 100)], [0, 1, 6.6]),
        # attacks caught at the same radius, 2.06 s apart
        ([(0, 100), (2.06, 100), (4.12, 104), (6.18, 100)], [0, 2.06, 4.12, 6.18]),
        # rings of other sizes
        ([(0, 100), (1, 300), (2, 140), (3, 100)], [0, 1, 2, 3]),
        # a real one while the sign is there
        ([(0, 100), (1, 100), (2, 100), (2.5, 200)], [0, 1, 2.5]),
    ])
    def test_circle_that_stays(self, looks, answered):
        ring, sent = Ring(), []
        for at, radius in looks:
            found = WindUp('far' if radius > RING_SMALL else 'ring', radius, .3) if radius else NO_WIND_UP
            found, ring = shrinking(found, ring, 1000. + at)
            if found.stage:
                sent.append(at)
        assert sent == answered
        # a cross has no radius, it is always one
        assert shrinking(WindUp('cross'), ring, 1000. + at) == (WindUp('cross'), ring)


class Touches:
    """Taps a builder sent: (milliseconds before the finger goes down, point)"""
    def __init__(self, monkeypatch, *modules):
        self.sent = sent = []

        class Builder:
            def __init__(self, device, contact=0):
                self.ms = 0

            def wait(self, ms):
                self.ms += ms
                return self

            def down(self, x, y):
                sent.append((self.ms, (x, y)))
                return self

            def commit(self):
                return self

            up = send = commit

        for module in modules:
            monkeypatch.setattr(module, 'TouchBuilder', Builder)


def middle(button):
    x1, y1, x2, y2 = button.button
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestDodge:
    @pytest.mark.parametrize('name, mode, wait, button', [
        ('windup_ring', 'dodge', 0, FIGHT_EVADE),
        ('windup_cross', 'dodge', 0, FIGHT_EVADE),
        ('windup_ring_abyss_boss', 'dodge', 90, FIGHT_EVADE),
        ('windup_gold_cross', 'parry', 0, FIGHT_COUNTER),
        ('windup_gold_ring', 'parry', PARRY_AFTER_MS, FIGHT_COUNTER),
        ('windup_gold_far', 'parry', PARRY_AFTER_MS + 110, FIGHT_COUNTER),
    ])
    def test_technique(self, monkeypatch, name, mode, wait, button):
        touches = Touches(monkeypatch, technique)
        tech = CombatTechnique()
        tech.device, tech.control_release = SimpleNamespace(image=frame(name)), lambda: None
        assert tech.tech_react(mode) == ('evade' if button is FIGHT_EVADE else 'counter')
        # one wind-up, one move
        assert tech.tech_react(mode) == ''
        (ms, point), = touches.sent
        assert point == middle(button) and abs(ms - wait) <= 15
        # the other colour asks for the other move
        tech._tech_ring_at = None
        assert tech.tech_react('parry' if mode == 'dodge' else 'dodge') == ''

    def test_frame_that_is_old(self, monkeypatch):
        # 0.2 s from the picture to the touch: a small ring's parry goes at once, a large one's does not wait it twice
        touches = Touches(monkeypatch, technique)
        monkeypatch.setattr(wind_up_module, 'time', SimpleNamespace(time=lambda: 1000.))
        for name in ('windup_gold_ring', 'windup_gold_far'):
            tech = CombatTechnique()
            tech.device = SimpleNamespace(image=frame(name), frame_time=999.85)
            tech.control_release = lambda: None
            assert tech.tech_react('parry')
        (ring, _), (far, _) = touches.sent
        assert ring == 0 and 45 <= far <= 75

    def test_fight_by_hand(self, monkeypatch):
        touches = Touches(monkeypatch, controller)
        fight = controller.CombatController.__new__(controller.CombatController)
        fight.device = SimpleNamespace(image=frame('windup_cross_10402'))
        for name, now, stage in (
                ('windup_cross_10402', 100., 'cross'), ('windup_cross_10402', 100.5, ''),
                ('windup_ring_abyss_boss', 110., 'far'), ('windup_none_mark', 120., '')):
            fight.device.image = frame(name)
            attack = fight._control_wind_up(now)
            assert attack.stage == stage
            if stage:
                assert fight._control_dodge(now, attack) == 'evade'
        assert [point for _, point in touches.sent] == [middle(FIGHT_EVADE)] * 2
        assert touches.sent[0][0] == 0 and 75 <= touches.sent[1][0] <= 105

    def test_circle_that_stays(self, monkeypatch):
        touches = Touches(monkeypatch, controller, technique)
        fight = controller.CombatController.__new__(controller.CombatController)
        tech = CombatTechnique()
        fight.device = tech.device = SimpleNamespace(image=frame('windup_ring'))
        tech.control_release = lambda: None
        for now in (100., 101.1, 102.2, 103.3):
            attack = fight._control_wind_up(now)
            if attack.stage:
                fight._control_dodge(now, attack)
            monkeypatch.setattr(technique.time, 'time', lambda now=now: now)
            assert tech.tech_react() == ('evade' if attack.stage else '')
        assert len(touches.sent) == 4 and attack == NO_WIND_UP
