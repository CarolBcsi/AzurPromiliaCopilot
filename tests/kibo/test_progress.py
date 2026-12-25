import pytest
from alasio.testing.screenshot import image

from module.config.config_file import ConfigFile
from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.catch_record import KiboCatchRecord
from tasks.kibo.progress import lock_progress


class TestLockProgress:
    @image('kibo/lock_1of5.webp')
    def test_one(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 1

    @image('kibo/lock_2of5_lifted.webp')
    def test_two_lifted(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 2

    @image('kibo/lock_2of5_pink.webp')
    def test_two_pink_sky(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 2

    @image('kibo/lock_3of5.webp')
    def test_three(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 3

    @image('kibo/lock_4of5.webp')
    def test_four(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 4

    @image('kibo/lock_5of5_lifted.webp')
    def test_full_lifted(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 5

    @image('kibo/starlink_selected_progress.webp')
    def test_full(self, main: KiboCatchUI):
        assert lock_progress(main.device.image) == 5

    @image('kibo/starlink_locked_held.webp')
    def test_no_banner(self, main: KiboCatchUI):
        # locked, a client without the banner: blue sky right of the crosshair is no banner
        assert lock_progress(main.device.image) is None


class TestCatchRecord:
    @pytest.fixture
    def file(self, tmp_path):
        return ConfigFile('t', 'kibo_catch', folder=str(tmp_path))

    def test_round_trip(self, file):
        record = KiboCatchRecord(file)
        assert record.count(500128) is None and record.time == 0
        assert record.set(500128, 0) and record.set(500044, 5)
        record.finish_read(now=100)
        record.save()
        again = KiboCatchRecord(file)
        assert (again.count(500128), again.count(500044), again.time) == (0, 5, 100)

    def test_a_lock_never_lowers_it(self, file):
        record = KiboCatchRecord(file)
        assert record.set(500044, 3)
        assert not record.set(500044, 1)
        assert record.caught(500044) and record.count(500044) == 4
        # The last one takes a number the game showed, nobody goes back to a species that is done
        assert not record.caught(500044) and record.count(500044) == 4
        assert record.set(500044, 9) and record.count(500044) == 5
        assert not record.caught(500044)

    def test_the_codex_page_counts_more(self, file):
        # Written by 0.4.29 to 0.4.31, without a mark: 磐甲兽 with the 5 of the 普隆 beside it
        file.save({'time': 100, 'counts': {'500137': 5, '500135': 5, '500044': 2}})
        record = KiboCatchRecord(file)
        assert record.unsure() == {500137, 500135}
        assert record.set(500137, 1, sure=True) and not record.set(500135, 5, sure=True)
        record.save()
        record = KiboCatchRecord(file)
        assert record.unsure() == set() and record.count(500137) == 1 and record.sure == {500135}
        # Done since: once more to its page
        record.set(500137, 5)
        assert record.unsure() == {500137}
