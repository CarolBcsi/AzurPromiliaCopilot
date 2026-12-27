"""
The language of the page, for the messages of the tasks: a page tells it to the backend for its own connection only, a
worker can not see it. Kept in config/page_lang.json, module.config.texts.interface_lang() reads it.
"""
import json
import os

from alasio.logger import logger

from module.config.texts import page_lang_file


def note(lang):
    """
    Args:
        lang (str): Language of the page that was opened, or switched, last
    """
    file = page_lang_file()
    try:
        with open(file, encoding='utf-8') as f:
            if json.load(f).get('lang') == lang:
                return
    except (OSError, ValueError, AttributeError):
        pass
    try:
        temp = f'{file}.tmp'
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump({'lang': lang}, f)
        os.replace(temp, file)
    except OSError as e:
        logger.warning(f'Language of the page not kept: {type(e).__name__}')


def install():
    """Every page names its language when it connects, and when the player chooses another"""
    from alasio.backend.topic.state import ConnState

    method = ConnState.rpc_methods['set_lang']
    if hasattr(method.func, 'apc_noted'):
        return
    set_lang = method.func

    async def noted_set_lang(self, lang):
        await set_lang(self, lang)
        # What the backend made of it, a page may name 'zh-Hans'
        note((await self.nav_state).lang)

    noted_set_lang.apc_noted = True
    method.func = noted_set_lang
