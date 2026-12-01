import os
import sys

from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.config_dev.parse.base import args_yaml_postprocess, i18n_json_postprocess
from alasio.ext.deep import deep_set
from alasio.ext.env import set_project_root
from alasio.logger import logger

LANGS = ('zh-CN', 'en-US')
ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI']


def _daily_dungeons():
    from tasks.dungeon.keywords import DailyDungeon
    return sorted(DailyDungeon.all(), key=lambda d: (d.tab_keyword.sort, d.sort))


def _crisis_stages():
    from tasks.crisis.keywords import CrisisStage
    return sorted(CrisisStage.all(), key=lambda s: (s.difficulty, s.kind != 'regular', s.sort))


class Generator(IndexGenerator):
    """
    Option lists of the stage selects come from the game data keywords, see docs/DATA.md
    """

    @args_yaml_postprocess('combat')
    def combat_options(cls, data):
        from tasks.weekly.keywords import WeeklyBoss
        data = deep_set(data, keys='Dungeon.args.Stage.option', value=[d.name for d in _daily_dungeons()])
        data = deep_set(data, keys='Dungeon.args.FallbackStage.option',
                        value=['next', 'none'] + [d.name for d in _daily_dungeons()])
        bosses = sorted(WeeklyBoss.all(), key=lambda b: b.sort)
        data = deep_set(data, keys='Weekly.args.Boss.option', value=[b.name for b in bosses])
        groups = {}
        for stage in _crisis_stages():
            groups.setdefault(f'CrisisTier{stage.difficulty}', []).append(stage.name)
        data = deep_set(data, keys='Crisis.args.Stage.option_dict', value=groups)
        return data

    @i18n_json_postprocess('combat')
    def combat_i18n(cls, data):
        from tasks.weekly.keywords import WeeklyBoss
        for lang in LANGS:
            for d in _daily_dungeons():
                label = f'{d.tab_keyword.text(lang)} - {d.text(lang)}'
                data = deep_set(data, keys=['Dungeon', 'Stage', lang, 'option_i18n', d.name], value=label)
                data = deep_set(data, keys=['Dungeon', 'FallbackStage', lang, 'option_i18n', d.name], value=label)
            for b in WeeklyBoss.all():
                data = deep_set(data, keys=['Weekly', 'Boss', lang, 'option_i18n', b.name], value=b.text(lang))
            surprise = '（惊喜）' if lang == 'zh-CN' else ' (surprise)'
            tier = '难度' if lang == 'zh-CN' else 'Tier '
            for stage in _crisis_stages():
                label = stage.text(lang).strip()
                if stage.kind != 'regular':
                    label += surprise
                data = deep_set(data, keys=['Crisis', 'Stage', lang, 'option_i18n', stage.name], value=label)
                data = deep_set(data, keys=['Crisis', 'Stage', lang, 'option_i18n', f'CrisisTier{stage.difficulty}'],
                                value=f'{tier}{ROMAN[stage.difficulty]}')
        return data

    @args_yaml_postprocess('home')
    def home_options(cls, data):
        from tasks.home.cook import cook_recipes
        from tasks.home.farm import SEEDS
        from tasks.home.feed import FOODS
        data = deep_set(data, keys='HomeCook.args.Recipe.option', value=[r.name for r in cook_recipes()])
        data = deep_set(data, keys='HomeFarm.args.Seed.option', value=list(SEEDS))
        data = deep_set(data, keys='HomeFeed.args.Foods.option', value=list(FOODS))
        return data

    @i18n_json_postprocess('home')
    def home_i18n(cls, data):
        from tasks.home.cook import cook_recipes
        from tasks.home.farm import SEEDS
        from tasks.home.feed import FOODS
        from tasks.home.keywords import HomeFood, HomeSeed
        for lang in ('zh-CN', 'en-US'):
            # en is empty in the current client, text() falls back to Chinese
            for recipe in cook_recipes():
                data = deep_set(data, keys=['HomeCook', 'Recipe', lang, 'option_i18n', recipe.name],
                                value=recipe.text(lang))
            for name in SEEDS:
                data = deep_set(data, keys=['HomeFarm', 'Seed', lang, 'option_i18n', name],
                                value=HomeSeed.find(name).text(lang))
            for name in FOODS:
                food = HomeFood.find(name)
                # one picture for every quality, show the name without the quality
                label = food.text(lang)
                if label.startswith('普通'):
                    label = label[2:]
                data = deep_set(data, keys=['HomeFeed', 'Foods', lang, 'option_i18n', name],
                                value=f'{label} (+{food.pet_satiety})')
        return data


def check_alasio():
    """
    The generated files depend on the patches of the Alasio build, a stale wheel
    regenerates them differently than CI does without any error
    """
    deploy = os.path.join(os.path.dirname(__file__), '../../deploy')
    if not os.path.isfile(os.path.join(deploy, 'check_alasio.py')):
        logger.warning('deploy/ is absent, the Alasio build is not checked')
        return
    sys.path.insert(0, os.path.abspath(deploy))
    from check_alasio import check_alasio as check
    problem = check()
    if problem:
        logger.critical(f'Stale alasio: {problem}')
        logger.critical('Rebuild it with python deploy/build_alasio.py and reinstall the wheel')
        raise SystemExit(1)


if __name__ == '__main__':
    check_alasio()
    set_project_root(__file__, up=3)
    entry = ModEntry.create(__file__, uppath=3)
    logger.info(f'ModEntry: {entry.data}')
    Generator(entry).generate()
