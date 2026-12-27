"""
What the player reads is there in every language of the messages, and in the one of the interface.
"""
import ast
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import trio

from module import notify
from module.config import texts
from module.config.config import Config
from module.config.texts import LANGS, game_name, interface_lang, message_lang, player_lang
from module.explain import EXPLAIN, update_first
from module.explain import LANGS as EXPLAIN_LANGS

ROOT = Path(__file__).resolve().parents[1]
KANA = re.compile('[\u3041-\u30fa]')
# Characters no Japanese text has, of the words these messages use
NO_JAPANESE = re.compile('[这们么给过还没为请个动击队战务关开闭继续从远边块对说话认识级连华买]')


def trees():
    for folder in ('module', 'tasks'):
        for path in (ROOT / folder).rglob('*.py'):
            source = path.read_text(encoding='utf-8')
            if 'notify' in source or 'words(' in source or 'special_report' in source or 'import text' in source:
                yield path.relative_to(ROOT), ast.parse(source)


def calls(tree, *names):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, 'id', '') or getattr(node.func, 'attr', '')
            if name in names:
                yield node, name


def literals(node):
    return ''.join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def is_message(tree, func):
    """If it is text() of module.notify or words() of module.config.texts, by its import: others have the name too"""
    if isinstance(func, ast.Attribute):
        return getattr(func.value, 'id', '') == 'notify'
    return any(isinstance(node, ast.ImportFrom) and node.module in ('module.notify', 'module.config.texts')
               and any(alias.name == func.id for alias in node.names) for node in ast.walk(tree))


def test_every_text_has_three_languages():
    seen = 0
    for path, tree in trees():
        for node, name in calls(tree, 'text', 'words'):
            own = path == Path('module/notify.py') and isinstance(node.func, ast.Name)
            if not (own or is_message(tree, node.func)) \
                    or any(isinstance(arg, ast.Starred) for arg in node.args):
                # keyword.text(lang), a table of texts
                continue
            seen += 1
            assert len(node.args) == 4, f'{path}:{node.lineno} has a language missing'
            zh, ja = literals(node.args[1]), literals(node.args[3])
            assert not NO_JAPANESE.search(ja), f'{path}:{node.lineno} {ja}'
            assert ja != zh or not re.search('[\u4e00-\u9fff]{4}', zh), f'{path}:{node.lineno} {ja}'
            if re.search('[\u4e00-\u9fff]{6}', ja):
                assert KANA.search(ja), f'{path}:{node.lineno} {ja}'
    assert seen > 100


def test_every_action_has_three_languages():
    """What APC did with a special kibo"""
    seen = 0

    def tuples(node):
        if isinstance(node, ast.IfExp):
            return tuples(node.body) + tuples(node.orelse)
        if isinstance(node, ast.BoolOp):
            return [row for value in node.values for row in tuples(value)]
        return [node] if isinstance(node, (ast.Tuple, ast.Constant, ast.JoinedStr)) else []

    for path, tree in trees():
        for node, name in calls(tree, 'special_report', 'notify_shiny', 'notify_special_kibo'):
            args = [k.value for k in node.keywords if k.arg == 'action'] + (
                node.args[2:3] if name == 'special_report' else [])
            for arg in args:
                for row in tuples(arg):
                    if isinstance(row, ast.Constant) and not row.value:
                        continue
                    seen += 1
                    assert isinstance(row, ast.Tuple) and len(row.elts) == 3, f'{path}:{row.lineno}'
                    assert KANA.search(literals(row.elts[2])), f'{path}:{row.lineno}'
    assert seen > 15


def tables():
    from module import report
    from tasks.grow.feed import GAIN_TEXT
    from tasks.kibo.lost_cards import ZERO_TEXT
    from tasks.story.parking import REASONS
    for table in (report.GAIN_TEXT, report.AMOUNT_TEXT, report.DUEL_LEFT, report.QUEST_WAITS, report.STATION_TEXT,
                  report.DELIVERY_WAITS, GAIN_TEXT, ZERO_TEXT, REASONS, notify.KIBO_KIND_TEXT,
                  notify.KIBO_RESULT_TEXT):
        yield from table.values()
    yield from notify.DIRECTIONS


def test_tables():
    for row in tables():
        assert len(row) == len(LANGS) and all(row), row
        assert not NO_JAPANESE.search(row[2]), row
        assert row[0].count('{') == row[2].count('{')


def test_reasons_in_japanese():
    assert EXPLAIN_LANGS == LANGS
    for key, entry in EXPLAIN.items():
        for part in (entry.titles, entry.causes, entry.steps):
            assert KANA.search(part[2]) and not NO_JAPANESE.search(part[2]), key
    assert update_first(EXPLAIN['stuck'], '9.9.9').step('ja-JP').startswith('まず 9.9.9 に更新')


def test_reasons_name_the_settings_as_the_page_does():
    """「APC 設定 → エミュレーター設定」 is what the player looks for"""
    names = set()
    for file in [*(ROOT / 'module/config').glob('*/*_i18n.json'), ROOT / 'module/config/_index/nav.index.json',
                 ROOT / 'module/config/_index/queue.index.json']:
        for line in re.findall(r'"(?:name|ja-JP)": "([^"]+)"', file.read_text(encoding='utf-8')):
            names.add(line)
    # Of Alasio, and buttons of the system
    names |= {'エミュレーターのフォルダー', '起動するインスタンス', '起動するエミュレーターの種類',
              'エミュレーター設定'}
    others = {'IP:ポート', 'USB デバッグを許可', '管理者として実行', 'カスタムパッケージ名', 'クラウドゲームのログイン'}
    for key, entry in EXPLAIN.items():
        for quoted in re.findall('「(.+?)」', entry.titles[2] + entry.causes[2] + entry.steps[2]):
            for part in quoted.split(' → '):
                fits = part in names | others or any(name.startswith(part + '（') for name in names)
                assert fits, f'{key}: {part}'


class TestLanguage:
    @pytest.fixture
    def folder(self, tmp_path, monkeypatch):
        (tmp_path / 'config').mkdir()
        monkeypatch.setattr(texts.env, 'PROJECT_ROOT', str(tmp_path))
        monkeypatch.setattr(texts, 'interface_lang', interface_lang)
        return tmp_path / 'config'

    def test_the_interface(self, folder):
        assert interface_lang() == ''
        for lang, shown in (('ja-JP', 'ja-JP'), ('zh-TW', 'zh-CN'), ('es-ES', 'en-US')):
            (folder / 'page_lang.json').write_text(json.dumps({'lang': lang}), encoding='utf-8')
            assert interface_lang() == shown
        for broken in ('', '[]', '{"lang": ""}', '{}'):
            (folder / 'page_lang.json').write_text(broken, encoding='utf-8')
            assert interface_lang() == ''

    def test_the_choice(self, folder, monkeypatch):
        config = Config('template', task='Notify')
        assert config.cross_get('Notify', 'Notify', 'Language') == 'auto'
        assert notify.notify_lang(config) == player_lang(config) == 'zh-CN'
        # Nothing chosen: as it was before there was a choice, also when the app has a language and no page was opened
        monkeypatch.setattr(texts, 'game_lang', lambda: 'jp')
        (folder / 'deploy.yaml').write_text('Webapp:\n  Lang: en-US\n', encoding='utf-8')
        assert notify.notify_lang(config) == 'zh-CN' and player_lang(config) == 'ja-JP'
        # A page in Chinese beside the JP client: many play there
        (folder / 'page_lang.json').write_text('{"lang": "zh-CN"}', encoding='utf-8')
        assert notify.notify_lang(config) == player_lang(config) == 'zh-CN'
        (folder / 'page_lang.json').write_text('{"lang": "ja-JP"}', encoding='utf-8')
        assert notify.notify_lang(config) == player_lang(config) == 'ja-JP'
        for lang in LANGS:
            config.cross_set('Notify', 'Notify', 'Language', lang)
            assert notify.notify_lang(config) == player_lang(config) == lang
        assert message_lang('of a newer version') == 'ja-JP'

    @pytest.mark.parametrize('app, cookie, asked, noted', [
        # The menu of the page was never used, or set to the system: the language of the browser, not a choice
        ('system', None, ['en-US'], ''),
        ('system', 'system', ['en-US', 'en-US'], ''),
        ('system', 'ja-JP', ['ja-JP'], 'ja-JP'),
        # The window of the app has no cookie, the app keeps the choice
        ('ja-JP', None, ['ja-JP'], 'ja-JP'),
        ('ja-JP', None, ['en-US'], ''),
        # Chosen in the open page
        ('system', None, ['en-US', 'ja-JP'], 'ja-JP'),
        ('system', 'ja-JP', ['ja-JP', 'zh-Hans'], 'zh-CN'),
    ])
    def test_the_page_is_noted(self, folder, monkeypatch, app, cookie, asked, noted):
        from alasio.backend.topic.state import ConnState, NavState

        from module.gui import page_lang

        method = ConnState.rpc_methods['set_lang']
        plain = method.func
        state = NavState()

        class Source:
            """What a page has: awaited it is the state, mutate() tells the topics that it changed"""

            def __await__(self):
                yield from trio.lowlevel.checkpoint().__await__()
                return state

            async def mutate(self):
                await trio.lowlevel.checkpoint()

        deploy = SimpleNamespace(config=SimpleNamespace(data=SimpleNamespace(Webapp=SimpleNamespace(Lang=app))))
        monkeypatch.setattr(page_lang, 'DeployConfig', lambda: deploy)
        cookies = {'alasio_lang': cookie} if cookie else {}
        page = SimpleNamespace(nav_state=Source(), server=SimpleNamespace(ws=SimpleNamespace(cookies=cookies)))
        try:
            page_lang.install()
            page_lang.install()
            for lang in asked:
                trio.run(method.call_async, page, {'lang': lang})
            assert interface_lang() == noted
            assert [file.name for file in folder.iterdir()] == (['page_lang.json'] if noted else [])
            # A page that is not as expected still gets its language
            page = SimpleNamespace(nav_state=Source())
            trio.run(method.call_async, page, {'lang': 'zh-TW'})
            assert state.lang == 'zh-TW' and interface_lang() == noted
        finally:
            method.func = plain


def test_names_of_the_game():
    assert game_name('小浮蝶', 'ja-JP') == 'ハルウ' and game_name('小浮蝶', 'zh-CN') == '小浮蝶'
    assert game_name('新芽山谷', 'ja-JP') == '芽吹の谷' and game_name('孵化桩', 'ja-JP') == '孵化ポスト'
    # As the JP client shows it, and what no table has
    for name in ('ハルウ', '某物', ''):
        assert game_name(name, 'ja-JP') == name


class TestSpecialKibo:
    @pytest.fixture
    def sent(self, monkeypatch):
        notify.reset_shiny_notify_cache()
        sent = []
        monkeypatch.setattr(notify, 'handle_notify', lambda cfg, **kw: sent.append(kw) or True)
        yield sent
        notify.reset_shiny_notify_cache()

    config = SimpleNamespace(config_name='jp', Error=SimpleNamespace(OnePushConfig='provider: bark\nkey: secret'),
                             Notify=SimpleNamespace(Language='ja-JP'))

    def test_messages(self, sent, monkeypatch):
        monkeypatch.setattr('module.base.lang.game_lang', lambda: 'jp')
        for label, title in (
                ('异色奇波 異彩のハルウ', '異彩のハルウを発見（芽吹の谷）'),
                ('珍迹奇波', '珍種のキボを発見（芽吹の谷）'), ('闪光奇波 迅狼', '輝くシュネルフを発見（芽吹の谷）'),

                ('可能是异色/特殊头目 小浮蝶', '特殊な個体の可能性があるハルウを発見（芽吹の谷）')):
            del sent[:]
            notify.notify_shiny(self.config, label=label, plane='新芽山谷', position=(-190., -582.))
            assert len(sent) == 1 and sent[0]['title'] == title
            assert '場所：芽吹の谷 (-190, -582)、「' in sent[0]['content'] and '設定：jp' in sent[0]['content']
            assert not NO_JAPANESE.search(sent[0]['title'] + sent[0]['content'])
        del sent[:]
        notify.notify_shiny(self.config, label='珍迹奇波（已抓到）', plane='新芽山谷', result='caught')
        assert sent[0]['title'] == '珍種のキボ：捕獲しました（芽吹の谷）'

    def test_the_boss_whose_name_is_not_clear(self, sent):
        from tasks.combat.field import FieldCombat
        fake = SimpleNamespace(config=self.config, minimap=SimpleNamespace(plane=100000, position=None))
        FieldCombat._notify_shiny_boss(fake, '迅狼', doubt=True)
        assert '可能性' in sent[0]['title'] and '名前を読み取れない' in sent[0]['content']
