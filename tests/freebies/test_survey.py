from alasio.testing.screenshot import image

from assets.base.popup.asset import GET_REWARD
from assets.freebies.asset import EVENT_CHECK, GET_SHOWCASE, SURVEY_CHECK
from tasks.freebies.freebies import Freebies
from tasks.freebies.survey import OCR_SURVEY_POINTS


def clicks(main):
    return [str(c) for c in main.device.clicks]


class TestSurvey:
    @image('freebies/survey_claimable.webp')
    def test_claimable(self, main: Freebies):
        # DAY1 at 10 points: the rewards of 6 and 10 points are reached, neither claimed yet
        assert main.appear(EVENT_CHECK)
        assert main.appear(SURVEY_CHECK)
        assert OCR_SURVEY_POINTS.ocr_single_line(main.device.image) == (10, 0, 10)
        assert str(main.survey_claimable_slot()) == 'SURVEY_REWARD_6'
        assert [str(day) for day in main.survey_days_waiting()] == ['SURVEY_DAY1']

    @image('freebies/survey_claimed.webp')
    def test_claimed(self, main: Freebies):
        # Both rewards turned into green checks, the red dot of DAY1 is gone
        assert main.appear(SURVEY_CHECK)
        assert main.survey_claimable_slot() is None
        assert main.survey_days_waiting() == []

    @image('freebies/get_showcase.webp')
    def test_showcase(self, main: Freebies):
        # 获得！ with the egg 曦光之蛋 alone, the first popup after the tap; the item list 获得 follows
        assert not main.appear(GET_REWARD)
        assert main.appear(GET_SHOWCASE)
        assert main.handle_get_showcase()
        assert clicks(main) == ['GET_SHOWCASE']
        x1, y1, x2, y2 = main.device.clicks[-1].button
        assert y1 >= 600, 'a tap below the item'
