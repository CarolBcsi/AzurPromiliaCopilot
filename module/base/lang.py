"""
The language the connected game shows its own words in: 'cn' or 'jp'.

The server decides it (``module/config/server.py``), the device applies it once it resolves the
package (``module/device/app_control.py``), and everything that reads the game's own words follows
it: which language's templates a ``Button`` loads, and which words an OCR result is compared with.
A CN word is never matched against a JP screen, or the other way round.
"""
from alasio.logger import logger

# Language of the game of this process, the attribute name of a Keyword and the suffix of an asset
GAME_LANG = 'cn'
_ON_CHANGE = []


def game_lang() -> str:
    """
    Returns:
        str: 'cn' or 'jp'
    """
    return GAME_LANG


def on_lang_change(func):
    """
    Register a callback to run when the language changes, as a decorator.
    The callback receives the new language.
    """
    _ON_CHANGE.append(func)
    return func


def set_game_lang(lang):
    """
    Set the language of the game of this process. Caches built for the previous language are dropped.

    Args:
        lang (str): 'cn' or 'jp', empty falls back to 'cn'
    """
    global GAME_LANG
    lang = lang or 'cn'
    if lang == GAME_LANG:
        return
    GAME_LANG = lang
    logger.attr('GameLang', lang)
    for func in _ON_CHANGE:
        func(lang)
