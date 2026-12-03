from alasio.testing.screenshot import image

from tasks.codex.record import CodexRecord
from tasks.home.hatch import egg_candidates
from tasks.home.home import Home
from tasks.kibo.keywords import KiboEgg


def ids(eggs):
    return sorted(e.id for e in eggs)


def codex(tmp_path, collected=()):
    record = CodexRecord(str(tmp_path / 'apc.codex.json'))
    record.update(collected, now=1)
    return record


class TestEggLabel:
    def test_full_name(self):
        assert ids(egg_candidates('小雪狼蛋')) == [30004004]
        # two eggs share the name
        assert ids(egg_candidates('普通奇波蛋·火')) == [30102001, 30202001]

    def test_cut_name(self):
        # the decoration in front of a label reads as dots
        assert ids(egg_candidates('. 普通的恩赞...')) == [20101001]
        fire = egg_candidates('普通奇波蛋...')
        assert len(fire) == 18 and all(e.cn.startswith('普通奇波蛋') for e in fire)
        assert ids(egg_candidates('恒光的星云...')) == [50001004]

    def test_unreadable(self):
        assert egg_candidates('') == []
        assert egg_candidates('...') == []


class TestHatchPanel:
    @image('home/hatch_panel_ready.webp')
    def test_options(self, main: Home, tmp_path):
        main._hatch_codex = codex(tmp_path)
        options = main.hatch_egg_options()
        # the 4 eggs in no slot, random eggs
        assert len(options) == 4
        assert all(ids(eggs) == [20101001] for _, _, eggs in options)
        assert all(rank[0] == 4 for rank, _, _ in options)
        rank, eggs = main.hatch_selected()
        assert ids(eggs) == [30102001, 30202001] and rank[0] == 4

    @image('home/hatch_panel_free_egg.webp')
    def test_selected(self, main: Home, tmp_path):
        main._hatch_codex = codex(tmp_path)
        rank, eggs = main.hatch_selected()
        assert ids(eggs) == [20101001]


class TestShowcase:
    @image('home/hatch_showcase.webp')
    def test_note(self, main: Home, tmp_path):
        record = codex(tmp_path, collected=[500258])
        main._hatch_codex = record
        species = main.hatch_showcase_note()
        assert species.cn == '火花雀'
        assert record.has(500156)
        assert CodexRecord(record.file).has(500156), 'saved'
        # seen again: nothing new
        assert main.hatch_showcase_note().cn == '火花雀'

    def test_egg_keywords(self):
        assert KiboEgg.find('火花雀蛋').pet == 500156
