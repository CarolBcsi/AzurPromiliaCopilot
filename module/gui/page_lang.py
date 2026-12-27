"""
The language of the page, for the messages of the tasks: a page tells it to the backend for its own connection only, a
worker can not see it. Only one the player chose counts: a page nobody set follows its browser, and a browser that was
opened for a look must not change the messages. Kept in config/page_lang.json, read by
module.config.texts.interface_lang().
"""
import json
import os

from alasio.deploy.config.model import DeployConfig
from alasio.logger import logger

from module.config.texts import page_lang_file


def note(lang):
    """
    Args:
        lang (str): The one chosen in the page that was opened, or switched, last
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


def is_chosen(cookies, lang):
    """
    Args:
        cookies (dict): Of the page when it connected. Its language menu keeps the choice there: a language, or
            'system'; nothing if the menu was never used
        lang (str): What the page shows

    Returns:
        bool: If the player chose it, in the page or in the app. False for the language of the browser
    """
    if cookies.get('alasio_lang', '') == lang:
        return True
    return DeployConfig().config.data.Webapp.Lang == lang


def install():
    """A page names its language when it connects, and again when the player takes another"""
    from alasio.backend.topic.state import ConnState

    method = ConnState.rpc_methods['set_lang']
    if hasattr(method.func, 'apc_noted'):
        return
    set_lang = method.func

    async def noted_set_lang(self, lang):
        await set_lang(self, lang)
        # The page has its language by now, what fails here is no error of its call
        try:
            # What the backend made of it, a page may name 'zh-Hans'
            lang = (await self.nav_state).lang
            before = getattr(self, 'apc_lang', '')
            self.apc_lang = lang
            if before and before != lang or not before and is_chosen(self.server.ws.cookies, lang):
                note(lang)
        except Exception as e:
            logger.warning(f'Language of the page not noted: {type(e).__name__}: {e}')

    noted_set_lang.apc_noted = True
    method.func = noted_set_lang
