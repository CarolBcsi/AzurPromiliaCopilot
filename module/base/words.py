"""
The game's own words that the code compares text with, in the language of the game.

Code names a word by its CN text, ``has_word(text, '限购')``. The word is looked up in ``words_jp.json``
(CN -> JP, taken from the ``words`` table of the two clients, plus the words read off the JP screens), and a
text matches if it holds the CN word or any JP word of it. CN and JP words never meet on one screen, so
matching both is safe whichever server is connected, and a constant defined at import needs no language.
"""
import json
import re
from pathlib import Path

from alasio.ext.cache import cached_property

_FILE = Path(__file__).with_name('words_jp.json')


class _Words:
    @cached_property
    def jp(self) -> "dict[str, list[str]]":
        return json.loads(_FILE.read_text(encoding='utf-8'))


_WORDS = _Words()


def variants(cn):
    """
    Args:
        cn (str): A word as the CN client shows it

    Returns:
        tuple[str, ...]: The word in CN, then every JP text of it
    """
    return (cn, *_WORDS.jp.get(cn, ()))


def has_word(text, cn):
    """
    Args:
        text (str): Text read off the screen
        cn (str): The word, as the CN client shows it

    Returns:
        bool: If the text holds the word in either language
    """
    return any(word in text for word in variants(cn))


def has_any_word(text, *cns):
    return any(has_word(text, cn) for cn in cns)


def word_pattern(cn):
    """
    Returns:
        str: A regex group matching the word in either language, to build patterns from
    """
    return '(?:' + '|'.join(re.escape(word) for word in variants(cn)) + ')'
