"""
Whose HP bar is shown is known all through a fight. Until 0.4.47 nothing was read any more after two readings, a level
counted as one: a second boss that joined was never looked at, not even a 星彩 one.
"""
import pytest

import cv2
import numpy as np
from pathlib import Path

from tasks.combat.boss_name import BOSS_NAME_OCR_INTERVAL, BOSS_NAME_SECONDS, BossLetters, BossNames
from tasks.world.keywords import WorldBoss

COMBAT = Path(__file__).parents[2] / 'collection' / 'combat'
LOOK = .2


def frame(name):
    return cv2.cvtColor(cv2.imread(str(COMBAT / f'{name}.webp')), cv2.COLOR_BGR2RGB)


# 钻山蜥 and 菜鸡 on their bars, and a look without letters
ONE, TWO = frame('field_elite'), frame('hp_blue')
COVERED = np.full_like(ONE, 120)


class Fight:
    """Looks every 0.2 s at what is given, with the names an OCR would read there"""

    def __init__(self, **kwargs):
        self.now = 100.
        self.text = ''
        self.read_at = []
        self.names = BossNames(self.read, **kwargs)

    def read(self, image):
        self.read_at.append(self.now)
        return self.text.pop(0) if isinstance(self.text, list) else self.text

    def looks(self, image, text, seconds, shown=True):
        """
        Returns:
            tuple[str, float]: Special name, and the seconds in which nothing may be pressed
        """
        self.text, waited = text, 0.
        for _ in range(round(seconds / LOOK)):
            special = self.names.look(image, shown, self.now)
            if special:
                return special, waited
            waited += LOOK * self.names.wait(self.now)
            self.now += LOOK
        return '', round(waited, 1)

    @property
    def number(self):
        return len(self.read_at)


def known(**kwargs):
    fight = Fight(**kwargs)
    assert fight.looks(ONE, '钻山蜥', 5) == ('', 0)
    assert fight.number == 2 and fight.names.names == ['钻山蜥']
    return fight


class TestLetters:
    def test_same_name(self):
        letters = BossLetters(ONE)
        assert letters and letters.same(ONE)
        # Whatever is behind it, and a hit that lights up the scene
        lit = np.where(ONE.min(axis=2, keepdims=True) >= 190, ONE, 255 - ONE // 3)
        assert letters.same(lit.astype(np.uint8))

    def test_other_name(self):
        assert BossLetters(ONE).share(TWO) < .6 and BossLetters(TWO).share(ONE) < .6

    def test_more_before_the_name(self):
        # The line is centred, 星彩 before the name moves it by one letter
        moved = ONE.copy()
        moved[14:44, 497:800] = ONE[14:44, 480:783]
        assert not BossLetters(ONE).same(moved)

    def test_no_letters(self):
        assert not BossLetters(COVERED) and not BossLetters(COVERED).same(COVERED)


class TestOneBoss:
    def test_two_readings_are_enough(self):
        fight = known()
        assert fight.looks(ONE, '', 60) == ('', 0) and fight.number == 2

    def test_a_flash_over_the_name(self):
        # One reading that says nothing, and the next look shows the letters again
        fight = known()
        assert fight.looks(COVERED, '', LOOK) == ('', LOOK)
        assert fight.looks(ONE, '', 30) == ('', 0) and fight.number == 3

    @pytest.mark.parametrize('seconds, readings', ((LOOK, 2), (3, 3)))
    def test_the_bar_is_gone_for_a_moment(self, seconds, readings):
        # For a look: the same boss. For longer: read once more, and nothing waits as the same letters are back
        fight = known()
        assert fight.looks(ONE, '', seconds, shown=False) == ('', 0)
        assert fight.looks(ONE, '钻山蜥', 30) == ('', 0) and fight.number == readings

    def test_it_fades_out(self):
        # The letters go before the bar: no long wait next to the others that still fight
        fight = known()
        fight.looks(COVERED, '', LOOK)
        assert fight.looks(COVERED, '', 10, shown=False)[1] <= fight.names.confirm

    def test_letters_that_cannot_be_kept(self):
        # Read, but too pale to be told again: read now and then, not on every look
        fight = Fight()
        assert fight.looks(COVERED, '钻山蜥', 30) == ('', 0)
        assert fight.number <= 30 / BOSS_NAME_OCR_INTERVAL + 2


class TestAnotherBoss:
    def test_special_one_in_place_of_the_first(self):
        fight = known()
        assert fight.looks(TWO, '星彩菜鸡', 5) == ('星彩菜鸡', 0)
        assert fight.read_at[-1] == fight.now, 'on the first look'

    @pytest.mark.parametrize('gap', (0, LOOK, 5))
    def test_its_name_is_not_read_at_once(self, gap):
        fight = known()
        fight.looks(TWO, '', gap, shown=False)
        special, waited = fight.looks(TWO, ['', 'Lv.63 ELITE', '异色菜鸡'], 5)
        # Nothing is pressed in between
        assert special == '异色菜鸡' and waited == pytest.approx(fight.now - 105 - gap)

    def test_a_word_that_may_be_special(self):
        # One letter is left of the word: nothing is pressed until it is told
        fight = known()
        special, waited = fight.looks(TWO, ['彩蓝羽西格尼', '', '', '彩蓝羽西格尼'], 5)
        assert special == '彩蓝羽西格尼' and waited > 0

    def test_a_doubt_that_stays(self):
        # Not told as a special one, and nothing is pressed
        fight = known()
        assert fight.looks(TWO, ['彩蓝羽西格尼'] + [''] * 99, 2.8) == ('', 2.8)
        assert not fight.names.unsure(fight.now - LOOK)
        assert fight.looks(TWO, [''] * 99, .4) == ('', .4) and fight.names.unsure(fight.now) == '彩蓝羽西格尼'

    def test_the_word_misread(self):
        # Another one than expected, and its 星彩 was read as 是彩: told by the second reading, not hit before it
        for boss in (None, WorldBoss.find('WorldBoss_1001010')):
            fight = known(boss=boss)
            special, waited = fight.looks(TWO, '是彩环影猴', 5)
            assert special == '是彩环影猴' and waited == pytest.approx(LOOK)

    def test_a_letter_too_many(self):
        # 12-07: 落星猫人, 落星猫心, 落星猫 within 1.2 s. No fight is given up for that, it waits until the name is read
        fight = Fight()
        assert fight.looks(ONE, ['落星猫人', '落星猫心'] + ['落星猫'] * 9, 5) == ('', pytest.approx(3 * LOOK))
        assert fight.names.names == ['落星猫'] and fight.number == 4

    def test_a_letter_that_stays(self):
        fight = Fight()
        assert fight.looks(ONE, '也环影猴', 3.2) == ('', pytest.approx(3.2))
        assert fight.names.unsure(fight.now) == '也环影猴' and fight.names.names == []

    def test_plain_one(self):
        # Read twice as the first one was, without a wait
        fight = known()
        assert fight.looks(TWO, '菜鸡', 30) == ('', 0)
        assert fight.number == 4 and fight.names.names == ['钻山蜥', '菜鸡']
        # And back to the first one
        assert fight.looks(ONE, '钻山蜥', 30) == ('', 0) and fight.number == 5

    def test_name_that_is_never_read(self):
        # It is fought after a moment, and read now and then
        fight = known()
        assert fight.looks(TWO, '', 30) == ('', pytest.approx(BOSS_NAME_SECONDS, abs=LOOK))
        assert fight.number <= 2 + BOSS_NAME_SECONDS / fight.names.confirm + 30 / BOSS_NAME_OCR_INTERVAL


class TestLevel:
    def test_a_level_is_no_name(self):
        # Live 12-24: 「Lv.63 ELITE」 twice, then nothing was read any more
        fight = Fight()
        special, waited = fight.looks(ONE, 'Lv.63ELITE', 10)
        assert not special and waited == pytest.approx(BOSS_NAME_SECONDS, abs=LOOK) and fight.names.names == []
        assert fight.looks(ONE, '星彩钻山蜥', 5)[0] == '星彩钻山蜥'

    def test_it_costs_little(self):
        fight = Fight()
        fight.looks(ONE, 'Lv.63ELITE', 60)
        assert fight.number <= BOSS_NAME_SECONDS / fight.names.confirm + 60 / BOSS_NAME_OCR_INTERVAL
