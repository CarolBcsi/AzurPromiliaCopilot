"""The UID of the player never reaches the log file, the console or the GUI. Every UID here is made up."""
import pytest
from alasio.logger import logger
from alasio.testing.screenshot import image

from module.base.base import ModuleBase
from module.base.redact import install, redact
from tasks.login.login import OCR_UPDATE_PROGRESS

NUMBER = '1' + '0' * 10


@pytest.mark.parametrize('text', [
    f'48ms UID:{NUMBER}', f'48msUID:{NUMBER}', f'UID:{NUMBER}', f'UID：{NUMBER}', f'uid = {NUMBER}',
    f'UlD: {NUMBER}', f'U1D:{NUMBER}', f'UID:{NUMBER[:3]} {NUMBER[3:7]} {NUMBER[7:]}',
    f"['8519/8519', '51ms UID:{NUMBER}']",
])
def test_redact(text):
    out = redact(text)
    assert '0000' not in out
    assert out.endswith(('***', "***']"))


@pytest.mark.parametrize('text', [
    '3.15M/s(21.39M/24.80M)', 'KiboSpecies_500185', 'UID bar at y=700..719', 'UID: 0', '1000091 幻彩的星结卡',
    'guid=' + '7' * 8, '127.0.0.1:16384',
])
def test_other_text_stays(text):
    assert redact(text) == text


def test_every_output_of_the_logger():
    install()  # a second call changes nothing
    with logger.mock_capture_writer() as capture:
        logger.info(f"[OCR_TEST 0.1s] ['48ms UID:{NUMBER}']")
        logger.bind(page='login').warning(f'UID:{NUMBER}')
        logger.raw(f'UID:{NUMBER}')
        logger.hr(f'UID:{NUMBER}', level=1)
        logger.attr('UID', NUMBER)
        try:
            raise ValueError(f'UID:{NUMBER}')
        except ValueError as e:
            logger.exception(e)
        assert capture.fd.any_contains('UID:***')
        # the mocked writer has a backend, the lines go there instead of stdout
        assert any('UID:***' in log['m'] for log in capture.backend.logs)
        assert not capture.fd.any_contains(NUMBER)
        assert NUMBER not in repr(list(capture.backend.logs))


class TestUpdateProgress:
    @image('login/resource_update.webp')
    def test_region_ends_above_the_uid(self, main: ModuleBase):
        assert OCR_UPDATE_PROGRESS.area[3] <= 690
        texts = [r.ocr_text for r in OCR_UPDATE_PROGRESS.detect_and_ocr(main.device.image)]
        assert texts == ['本地资源比对中']
