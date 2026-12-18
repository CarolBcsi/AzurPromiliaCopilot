from alasio.testing.screenshot import image

from module.config.config_file import ConfigFile
from tasks.base.page import page_codex
from tasks.codex.codex import KiboCodex, card_collected, fill_page
from tasks.codex.keywords import CodexEntry
from tasks.codex.record import CodexRecord


def label(text):
    return CodexEntry.find_label(text)


class TestEntries:
    def test_order(self):
        # the cards of page 1, the codex skips NO.11 and has NO.11A
        assert [e.label for e in CodexEntry.ordered()[:14]] == [
            'NO.1', 'NO.2', 'NO.3', 'NO.4', 'NO.5', 'NO.6', 'NO.7', 'NO.8', 'NO.9', 'NO.10', 'NO.11A', 'NO.12',
            'NO.12A', 'NO.13']
        # 216 since the 12-17 update (NO.159A 薄金鬼)
        assert len(CodexEntry.instances) == 216
        assert CodexEntry.ordered()[-1].label == 'NO.200A'

    def test_label(self):
        assert label('N0.1').cn == '小芽狐'
        assert label('NO.12').species == 500023
        assert label('NO.12A').species == 500297 and label('NO.12A').special
        assert label('NO.83B').cn == '乌尔·狼神降临'
        assert label('NO,7').cn == '河狸仔'
        assert label('NO.11') is None
        assert label('') is None

    def test_species(self):
        assert label('NO.56').species_keyword.cn == '迅狼'


class TestFillPage:
    def test_both_ends(self):
        page = fill_page({0: label('NO.1'), 11: label('NO.12')})
        assert [page[slot].label for slot in range(12)] == [e.label for e in CodexEntry.ordered()[:12]]

    def test_not_in_order(self):
        # a filter or a misread: the ends do not span the page, nothing is guessed
        page = fill_page({0: label('NO.1'), 11: label('NO.40')})
        assert sorted(page) == [0, 11]

    def test_unread(self):
        assert fill_page({0: None, 11: label('NO.12')}) == {11: label('NO.12')}


class TestCodexPage:
    @image('freebies/codex.webp')
    def test_page_one(self, main: KiboCodex):
        assert main.ui_get_current_page() == page_codex
        cards = main.codex_cards()
        assert [c.entry.label for c in cards] == [e.label for e in CodexEntry.ordered()[:12]]
        assert [c.entry.label for c in cards if c.collected] == ['NO.1', 'NO.2', 'NO.8', 'NO.12']

    @image('codex/page_08.webp')
    def test_page_suffixes(self, main: KiboCodex):
        cards = main.codex_cards()
        assert [c.entry.label for c in cards] == ['NO.79', 'NO.80', 'NO.81', 'NO.82', 'NO.83', 'NO.83A', 'NO.83B',
                                                  'NO.84', 'NO.85', 'NO.86', 'NO.87', 'NO.88']
        assert [c.entry.label for c in cards if c.collected] == ['NO.79', 'NO.82', 'NO.83A']

    @image('codex/page_18.webp')
    def test_last_page(self, main: KiboCodex):
        # 11 cards, no arrow to a next page
        cards = main.codex_cards()
        assert [c.entry.label for c in cards] == [e.label for e in CodexEntry.ordered()[-11:]]
        assert [c.entry.label for c in cards if c.collected] == ['NO.199']

    @image('freebies/codex_reward.webp')
    def test_page_one_reward(self, main: KiboCodex):
        # the button 调查奖励 at the bottom right changes nothing
        assert [slot for slot in range(12) if card_collected(main.device.image, slot)] == [0, 1, 7, 11]


class TestRecord:
    def test_record(self, tmp_path):
        record = CodexRecord(ConfigFile('apc', 'codex', folder=str(tmp_path)))
        assert not record.known and record.missing() == []
        assert not record.is_missing(500261)
        record.update([500258, 500259, 500262], now=1000)
        assert record.known and record.has(500258)
        assert record.is_missing(500261) and not record.is_missing(500258)
        assert record.missing()[0].label == 'NO.3'
        # a species without a card is never missing
        assert not record.is_missing(198003)
        assert record.add(500261) and not record.add(500261)
        record.save()
        again = CodexRecord(ConfigFile('apc', 'codex', folder=str(tmp_path)))
        assert again.collected == {500258, 500259, 500261, 500262} and again.time == 1000
        assert again.age(now=1600) == 600
