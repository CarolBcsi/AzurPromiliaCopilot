"""
The names the GUI shows, for the logs and messages of the tasks: read from the generated texts of module/config, so
nothing is written twice.
"""
import functools
import json
import os
from pathlib import Path

import yaml
from alasio.ext import env

from module.base.lang import game_lang

ROOT = Path(__file__).resolve().parent
# Languages of the messages. The interface has more: who reads one of those gets the nearest
LANGS = ('zh-CN', 'en-US', 'ja-JP')
NEAREST = {'zh-TW': 'zh-CN'}


@functools.lru_cache(maxsize=None)
def _task_names():
    return json.loads((ROOT / '_index/queue.index.json').read_text(encoding='utf-8'))


@functools.lru_cache(maxsize=None)
def _group_texts():
    texts = {}
    for file in sorted(ROOT.glob('*/*_i18n.json')):
        texts.update(json.loads(file.read_text(encoding='utf-8')))
    return texts


def task_name(task, lang='zh-CN'):
    """
    Returns:
        str: '野外宝箱' of 'Chest', the task itself if it has no name
    """
    return _task_names().get(task, {}).get(lang) or task


def setting_name(group, arg, lang='zh-CN'):
    return _group_texts().get(group, {}).get(arg, {}).get(lang, {}).get('name') or arg


def words(lang, zh, en, ja):
    """
    Returns:
        str: The one of `lang`
    """
    return {'en-US': en, 'ja-JP': ja}.get(lang, zh)


def page_lang_file():
    return os.path.join(str(env.PROJECT_ROOT), 'config', 'page_lang.json')


def interface_lang():
    """
    Returns:
        str: Language of the page that was opened last (module/gui/page_lang.py writes it down), else the one chosen in
            the app; one of LANGS, '' if neither is known
    """
    lang = ''
    try:
        lang = json.loads(Path(page_lang_file()).read_text(encoding='utf-8'))['lang']
    except (OSError, ValueError, KeyError, TypeError):
        try:
            text = Path(str(env.PROJECT_ROOT), 'config', 'deploy.yaml').read_text(encoding='utf-8')
            lang = yaml.safe_load(text)['Webapp']['Lang']
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
            pass
    if not lang or lang == 'system':
        return ''
    lang = NEAREST.get(lang, lang)
    return lang if lang in LANGS else 'en-US'


def message_lang(choice):
    """
    Args:
        choice (str): Notify.Language, 'auto' for the language of the interface

    Returns:
        str: One of LANGS. With nothing known of the interface that of the game: 'ja-JP' or 'zh-CN'
    """
    if choice in LANGS:
        return choice
    return interface_lang() or ('ja-JP' if game_lang() == 'jp' else 'zh-CN')


def player_lang(config):
    """
    Returns:
        str: The language of a line that is for the player, the one of the messages (通知)
    """
    return message_lang(config.cross_get('Notify', 'Notify', 'Language', default='auto'))


@functools.lru_cache(maxsize=None)
def _game_names():
    from module.ocr.keyword import normalize
    from tasks.combat.keywords import CharacterKit
    from tasks.crisis.keywords import CrisisStage
    from tasks.event.keywords import GameEvent
    from tasks.gather.keywords import CollectionBuilding
    from tasks.grow.keywords import Gear, GearSet
    from tasks.home.keywords import HomeBuilding
    from tasks.item.keywords import Item
    from tasks.kibo.keywords import KiboSpecies
    from tasks.kiboduel.keywords import DuelStage
    from tasks.map.keywords import MapPlane
    from tasks.story.keywords import Quest
    names = {}
    for cls in (CharacterKit, KiboSpecies, Gear, GearSet, MapPlane, CrisisStage, HomeBuilding, CollectionBuilding,
                Item, GameEvent, DuelStage, Quest):
        for row in cls.instances.values():
            if row.jp:
                names.setdefault(normalize(row.cn), row.jp)
    return names


def game_name(name, lang):
    """
    A name of the game for a message. The records keep the CN name of a character, a kibo, a piece of gear or a map,
    the JP client knows it by another.

    Args:
        name (str): As the record has it, any language. Gear may have its level behind it, 暗华缭乱 +8
        lang (str): Of the message

    Returns:
        str: The JP name for 'ja-JP' if the game data has one, else `name`. No client shows an English one
    """
    if lang != 'ja-JP' or not name:
        return name
    from module.ocr.keyword import normalize
    plain, plus, level = name.rpartition(' +')
    if not plus or not level.isdigit():
        plain, plus, level = name, '', ''
    found = _game_names().get(normalize(plain))
    return found + plus + level if found else name


def option_name(group, arg, value, lang='zh-CN'):
    """
    Returns:
        str: The label of an option, the value itself if it is no option
    """
    if isinstance(value, bool):
        return words(lang, *(('开启', 'on', 'オン') if value else ('关闭', 'off', 'オフ')))
    return str(_group_texts().get(group, {}).get(arg, {}).get(lang, {}).get('option_i18n', {}).get(value, value))
