from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.config_dev.parse.base import args_yaml_postprocess, i18n_json_postprocess
from alasio.ext.deep import deep_set
from alasio.ext.env import set_project_root
from alasio.logger import logger


class Generator(IndexGenerator):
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


if __name__ == '__main__':
    set_project_root(__file__, up=3)
    entry = ModEntry.create(__file__, uppath=3)
    logger.info(f'ModEntry: {entry.data}')
    Generator(entry).generate()
