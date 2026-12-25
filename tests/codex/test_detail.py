import pytest
from alasio.testing.screenshot import image

from module.base.lang import set_game_lang
from module.config.config_file import ConfigFile
from tasks.codex.detail import KiboCodexDetailUI, parse_star_bar
from tasks.codex.keywords import CodexEntry
from tasks.kibo.catch_record import KiboCatchRecord


def order(label):
    return CodexEntry.find_label(label).order


class TestStarBar:
    def test_parse(self):
        assert parse_star_bar('星结成功可获取 X100 还可获取5次数奖励') == 0
        assert parse_star_bar('星结成功可获取X50 还可获取4次数奖励') == 1
        assert parse_star_bar('星絆成功ポーナスX50 残りあと3回') == 2
        # the exp and the catches left must fit
        assert parse_star_bar('星结成功可获取 X100 还可获取4次数奖励') is None
        assert parse_star_bar('星结成功可获取 X50 还可获取5次数奖励') is None
        assert parse_star_bar('星结成功可获取') is None

    @image('kibo_skill/detail_0of3.webp')
    def test_none_yet(self, main: KiboCodexDetailUI):
        assert main.codex_star_count() == 0

    @image('kibo_skill/detail_done_two_lines.webp')
    def test_all_done(self, main: KiboCodexDetailUI):
        assert main.codex_star_count() == 5

    @image('kibo/codex_strip_dragged.webp')
    def test_strip_dragged(self, main: KiboCodexDetailUI):
        assert main.codex_star_count() == 1
        strip = main.codex_strip()
        assert strip[order('NO.11A')] == 193 and strip[order('NO.14')] == 883 and len(strip) == 6

    @image('kibo_skill/detail_0of3.webp')
    def test_strip(self, main: KiboCodexDetailUI):
        strip = main.codex_strip()
        assert strip[order('NO.8')] == 172 and strip[order('NO.12A')] == 862 and len(strip) == 6


class TestJP:
    @pytest.fixture(autouse=True)
    def jp(self):
        set_game_lang('jp')
        yield
        set_game_lang('cn')

    @image('kibo_skill/jp_detail_0of3.webp')
    def test_bar(self, main: KiboCodexDetailUI):
        assert main.codex_star_count() == 2
        assert main.codex_strip()[order('NO.1')] == 172


def test_codex_detail_open_without_cached_screenshot(monkeypatch):
    """Cold start (device.image is None) must call ui_ensure instead of crashing in ui_page_appear."""
    from types import SimpleNamespace
    from tasks.base.page import page_codex

    ui = KiboCodexDetailUI.__new__(KiboCodexDetailUI)
    ui.device = SimpleNamespace(image=None, has_cached_screenshot=lambda: False)
    ensured = []
    monkeypatch.setattr(ui, 'ui_page_appear', lambda page: pytest.fail('must not match against None image'))
    monkeypatch.setattr(ui, 'ui_ensure', lambda page: ensured.append(page))
    monkeypatch.setattr(ui, 'wait_until_stable', lambda *a, **kw: None)
    monkeypatch.setattr(ui, 'codex_label', lambda idx: None)
    monkeypatch.setattr(ui, 'ui_goto', lambda page: None)

    assert ui.codex_detail_open(CodexEntry.find_label('NO.1')) is False
    assert ensured == [page_codex]


@pytest.fixture
def codex(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from tasks.codex import detail
    file = ConfigFile('t', 'kibo_catch', folder=str(tmp_path))
    monkeypatch.setattr(detail.KiboCatchRecord, 'for_config', lambda config: KiboCatchRecord(file))
    ui = KiboCodexDetailUI.__new__(KiboCodexDetailUI)
    ui.config = SimpleNamespace(config_name='t')
    # Label -> catches its page shows, those without one do not open
    ui.pages, ui.asked = {}, []

    def show(entry):
        ui.asked.append(entry.label)
        ui.shown = ui.pages.get(entry.label)
        return ui.shown is not None
    monkeypatch.setattr(ui, 'codex_detail_open', show)
    monkeypatch.setattr(ui, 'codex_strip_goto', show)
    monkeypatch.setattr(ui, '_codex_star_count_stable', lambda: ui.shown)
    monkeypatch.setattr(ui, 'codex_detail_close', lambda: True)
    return ui


def species(*labels):
    return [CodexEntry.find_label(label).species for label in labels]


def test_the_page_counts_more_than_the_record(codex):
    one, two, three = species('NO.1', 'NO.2', 'NO.3')
    record = detail_record(codex)
    for ident in (one, two):
        record.set(ident, 5)
    record.save()
    codex.pages = {'NO.1': 5, 'NO.2': 1, 'NO.3': 3}
    assert codex.codex_stars_read([one, two, three]) == 3
    record = detail_record(codex)
    assert [record.count(s) for s in (one, two, three)] == [5, 1, 3] and record.unsure() == set()


def test_a_codex_that_cannot_be_read_ends_it(codex):
    labels = ['NO.1', 'NO.2', 'NO.3', 'NO.4', 'NO.5', 'NO.6']
    codex.pages = {'NO.2': 5}
    assert codex.codex_stars_read(species(*labels)) == 1
    assert codex.asked == labels[:4]


def detail_record(codex):
    from tasks.codex import detail
    return detail.KiboCatchRecord.for_config(codex.config)
