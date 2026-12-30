from alasio.testing.screenshot import image

from tasks.home.home import Home
from tasks.home.totem import OCR_TOTEM_COST, OCR_TOTEM_TITLE, parse_cost, parse_title, totem_goods, totem_steps


class TestTotem:
    def test_goods(self):
        goods = totem_goods()
        assert len(goods) == 10 and all(g.price == 5000 for g in goods)

    def test_parse(self):
        assert parse_title('风语图腾·Lv1') == (140002, 1)
        assert parse_title('活力图腾 Lv.12') == (140010, 12)
        assert parse_title('图腾') is None
        assert parse_title('流光图腾·Ly1') == (140008, 1)
        # JP, live 12-30
        assert parse_title('生命のトーテム·Lv1') == (140010, 1) and parse_cost('10KL') == 10000
        assert parse_cost('1万') == 10000 and parse_cost('16万') == 160000 and parse_cost('') == 0

    def test_steps(self):
        # 风语 Lv1 placed, the team is 风 / 冰 / 雷: its Lv2 for the 1万 of the dialog; 炽烈 (火) is left
        steps = totem_steps({140002: 1, 140001: 1}, {53, 56, 58, 5}, 200000)
        assert [(s.node.build_id, s.node.lv, s.coin_cost) for s in steps] == [(140002, 2, 10000)]
        assert [s.coin_cost for s in totem_steps({140002: 2}, {53}, 200000)] == [20000]
        # past MaxCost nothing
        assert totem_steps({140002: 9}, {53}, 200000) == []

    @image('home/totem_upgrade.webp')
    def test_dialog(self, main: Home):
        assert parse_title(OCR_TOTEM_TITLE.ocr_single_line(main.device.image)) == (140002, 1)
        assert parse_cost(OCR_TOTEM_COST.ocr_single_line(main.device.image)) == 10000


class TestBar:
    @image('home/scene_bar_two.webp')
    def test_two(self, main: Home):
        from assets.home.scene.asset import SHORTCUT_BAR
        assert main.appear(SHORTCUT_BAR)
        assert main.build_shortcut_cells() == {0: 1, 1: 1}
        assert not main.is_build_mode()

    @image('home/scene_bar_seeds.webp')
    def test_seeds(self, main: Home):
        # standing on a field the bar holds the seeds: it is not the 快捷栏
        from assets.home.scene.asset import SHORTCUT_BAR
        assert not main.appear(SHORTCUT_BAR)

    @image('home/scene_build_sky.webp')
    def test_build_mode_sky(self, main: Home):
        # the title 建造模式 fades into a bright sky, the rotate button tells it
        assert main.is_build_mode()


class TestSurvey:
    def survey(self, totems, found=None, searched=()):
        """Totems standing at spots (x, z) -> (build, level); the walk arrives everywhere"""
        from types import SimpleNamespace

        from tasks.home.totem import HomeTotem, TotemRecord
        main = HomeTotem.__new__(HomeTotem)
        main.config = SimpleNamespace(is_template_config=True)
        record = TotemRecord.__new__(TotemRecord)
        record.readonly, record.found, record.complete = True, dict(found or {}), True
        record.searched, record.surveyed, record.dense = list(searched), False, False
        state = SimpleNamespace(at=None, walks=0)

        def goto(plane, spot, threshold=None):
            state.at, state.walks, state.threshold = spot, state.walks + 1, threshold
            return True

        main.home_expansion = lambda: 2
        main.world_goto = goto
        main.totem_open = lambda: totems.get(state.at)
        main.totem_close = lambda: None
        main.world_position = lambda: (None, state.at)
        return main, record, state

    def test_finds_all(self):
        from tasks.home.place import place_areas, place_spots
        spots = place_spots(place_areas(2), (1, 1))
        builds = [g.id for g in totem_goods()]
        totems = {spots[i * 7]: (140001 + i, 1) for i in range(10)}
        main, record, state = self.survey(totems)
        found = sum(main.totem_survey(record) for _ in range(3))
        assert found == 10
        assert sorted(record.found) == list(range(140001, 140011))
        assert all(record.found[build][:2] == spot for spot, (build, _) in totems.items())
        # stops once all ten are known, before the end of the spots
        assert state.walks < len(spots) and not record.surveyed
        assert len(builds) == 10

    def test_bounded_and_resumed(self):
        from tasks.home.place import place_areas, place_spots
        spots = place_spots(place_areas(2), (1, 1))
        main, record, state = self.survey({})
        main.totem_survey(record)
        assert len(record.searched) == 80 and not record.surveyed
        # the next runs go on with the spots not seen, the last one marks the survey done
        main.totem_survey(record)
        main.totem_survey(record)
        assert len(record.searched) == len(spots) and record.surveyed


def test_dense_survey():
    # after the first survey, ~2.8 m apart and walked to 0.8 m; done when its 616 spots are walked
    survey = TestSurvey().survey
    main, record, state = survey({})
    record.surveyed = True
    for _ in range(8):
        main.totem_survey(record, dense=True)
    assert state.threshold == 0.8 and record.dense
    assert len(record.searched) >= 600


class TestSurveyDue:
    def main(self, coins, found=0, dense=False):
        from types import SimpleNamespace

        from tasks.home.totem import HomeTotem, TotemRecord
        main = HomeTotem.__new__(HomeTotem)
        main.config = SimpleNamespace(HomeCoin=SimpleNamespace(Value=coins))
        record = TotemRecord.__new__(TotemRecord)
        record.found = {140001 + i: (0., 0., 1) for i in range(found)}
        record.dense = dense
        return main, record

    def test_waits_for_coins(self):
        # 12-21: ~904k coins under the ~1.6M of the reserves, no walk for positions that buy nothing
        main, record = self.main(904482, found=3)
        assert not main.totem_survey_due(record, 1_600_000)
        main, record = self.main(1_700_000, found=3)
        assert main.totem_survey_due(record, 1_600_000)

    def test_done(self):
        main, record = self.main(9_000_000, found=10)
        assert not main.totem_survey_due(record, 0)
        main, record = self.main(9_000_000, found=3, dense=True)
        assert not main.totem_survey_due(record, 0)
