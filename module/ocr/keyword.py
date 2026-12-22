"""
Keyword objects generated from game data (SRC style).

A keyword is one row of game data (a stage family, a quest, an item ...) with its
id, a stable variable name and the in-game text per language. Generated modules live
in tasks/<feature>/keywords/*.py, see dev_tools/keyword_extract.py and docs/DATA.md.

    from tasks.dungeon.keywords import DailyDungeon_101
    DailyDungeon_101.cn                     # '银光闪闪'
    DailyDungeon.find('银光闪闪')            # by in-game text, any language
    DailyDungeon.find(101)                  # by id
    DailyDungeon.find('DailyDungeon_101')   # by variable name, e.g. a config option
    DailyDungeon.find_ocr('银光闪闪 II')      # tolerant, for OCR results
"""
import difflib
import re
import unicodedata
from dataclasses import dataclass, fields
from functools import cached_property
from typing import TYPE_CHECKING, ClassVar, Dict, List, Optional, Self, Type, TypeVar

from module.exception import ScriptError

LANGUAGES = ('cn', 'en', 'jp')
# Alasio GUI language -> keyword attribute
GUI_LANG = {'zh-CN': 'cn', 'en-US': 'en', 'ja-JP': 'jp'}

# Roman numerals become latin letters in NFKC (Ⅱ -> II), keep them.
REGEX_REMOVE = re.compile(r'[\s​﻿]+')


def normalize(text):
    """
    Normalise a text for comparison: NFKC (full-width -> half-width, Ⅱ -> II),
    lowercase, without whitespace, punctuation and symbols.

    Examples:
        normalize('管管奇波，救救草药') == normalize('管管奇波,救救草药') == '管管奇波救救草药'
        normalize('完成5笔家园交易站订单 ') == '完成5笔家园交易站订单'
    """
    text = unicodedata.normalize('NFKC', str(text)).lower()
    text = REGEX_REMOVE.sub('', text)
    return ''.join(c for c in text if not unicodedata.category(c).startswith(('P', 'S', 'Z', 'C')))


_NAMES = {'size': -1, 'index': {}}


def _all_subclasses(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from _all_subclasses(sub)


def names_of(cn):
    """
    A thing the code names by its CN text is shown by the game in its own language: the texts of it in every
    language, normalised, from every keyword that has this CN text.

    Args:
        cn (str): The CN text, e.g. a recipe name

    Returns:
        tuple[str, ...]: normalize(cn) first, then the other languages (JP names of the keywords of that name)
    """
    classes = list(_all_subclasses(Keyword))
    size = sum(len(c.instances) for c in classes)
    if size != _NAMES['size']:
        index = {}
        for c in classes:
            for kw in c.instances.values():
                names = index.setdefault(normalize(kw.cn), [])
                for lang in LANGUAGES[1:]:
                    text = normalize(getattr(kw, lang, ''))
                    if text and text not in names:
                        names.append(text)
        _NAMES.update(size=size, index=index)
    key = normalize(cn)
    return (key, *_NAMES['index'].get(key, ()))


class KeywordNotFound(ScriptError):
    pass


if TYPE_CHECKING:
    T = TypeVar('T')

    class Instances:
        """
        What `instances` is to a type checker: of each class a dict of its own kind, so that a field a class does not
        have is found (dev_tools/check_fields.py). At runtime it is a plain dict.
        """

        def __get__(self, instance, owner: Type[T]) -> Dict[int, T]: ...


@dataclass(repr=False, eq=False)
class Keyword:
    id: int
    name: str
    cn: str
    en: str
    jp: str

    # Key: instance id. Every subclass gets its own dict, see __init_subclass__. Not declared again in a subclass, that
    # hides its type
    instances: ClassVar['Instances'] = {}

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.instances = {}

    def __post_init__(self):
        if self.id in self.__class__.instances:
            raise ScriptError(f'Duplicate {self.__class__.__name__} id: {self.id}')
        self.__class__.instances[self.id] = self

    def __str__(self):
        return f'{self.__class__.__name__}({self.name})'

    __repr__ = __str__

    def __eq__(self, other):
        return type(self) is type(other) and self.id == other.id

    def __hash__(self):
        return hash((self.__class__.__name__, self.id))

    def __bool__(self):
        return True

    def text(self, lang='cn'):
        """
        Args:
            lang: 'cn', 'en', 'jp' or a GUI language such as 'zh-CN'

        Returns:
            str: The text in that language, falls back to cn if absent
        """
        lang = GUI_LANG.get(lang, lang)
        return getattr(self, lang, '') or self.cn

    @cached_property
    def normalized(self) -> Dict[str, str]:
        return {lang: normalize(getattr(self, lang)) for lang in LANGUAGES if getattr(self, lang)}

    def keywords(self, lang=None) -> List[str]:
        """Normalised texts to compare with, of one language or all."""
        if lang is None:
            return list(self.normalized.values())
        lang = GUI_LANG.get(lang, lang)
        value = self.normalized.get(lang)
        return [value] if value else []

    def to_dict(self):
        return {f.name: getattr(self, f.name) for f in fields(self)}

    """
    Class methods
    """

    @classmethod
    def all(cls) -> List[Self]:
        return list(cls.instances.values())

    @classmethod
    def find(cls, name, lang=None) -> Self:
        """
        Exact lookup.

        Args:
            name: Keyword instance, id (int or digit str), variable name, or in-game text
            lang: Language of the in-game text, None for any

        Raises:
            KeywordNotFound:
        """
        result = cls.find_or_none(name, lang=lang)
        if result is None:
            raise KeywordNotFound(f'Cannot find a {cls.__name__} matching "{name}"')
        return result

    @classmethod
    def find_or_none(cls, name, lang=None) -> Optional[Self]:
        if isinstance(name, cls):
            return name
        if isinstance(name, int) or (isinstance(name, str) and name.isdigit()):
            instance = cls.instances.get(int(name))
            if instance is not None:
                return instance
        if isinstance(name, str):
            for instance in cls.instances.values():
                if instance.name == name:
                    return instance
        found = cls.find_all(name, lang=lang)
        return found[0] if found else None

    @classmethod
    def find_all(cls, name, lang=None) -> List[Self]:
        """All instances whose text equals `name` after normalisation (texts are not unique)."""
        target = normalize(name)
        if not target:
            return []
        return [i for i in cls.instances.values() if target in i.keywords(lang)]

    @classmethod
    def find_ocr(cls, text, lang=None, threshold=0.75, candidates=None) -> Optional[Self]:
        """
        Tolerant lookup for OCR results.

        1. Exact match after normalisation.
        2. The OCR text contains exactly one keyword, longest wins (e.g. "银光闪闪II" -> 银光闪闪).
        3. Best similarity ratio >= threshold (single wrong / missing characters).

        Args:
            text (str): OCR result
            lang: Language, None for any
            threshold (float): Minimum difflib ratio for step 3
            candidates (list[Keyword]): Restrict the search, e.g. the keywords of the current tab

        Returns:
            Keyword or None
        """
        target = normalize(text)
        if not target:
            return None
        pool = list(candidates) if candidates is not None else list(cls.instances.values())
        for instance in pool:
            if target in instance.keywords(lang):
                return instance
        contained = []
        for instance in pool:
            for keyword in instance.keywords(lang):
                if len(keyword) >= 2 and keyword in target:
                    contained.append((len(keyword), instance))
        if contained:
            contained.sort(key=lambda x: -x[0])
            if len(contained) == 1 or contained[0][0] > contained[1][0] or contained[0][1] is contained[1][1]:
                return contained[0][1]
        best, best_ratio = None, 0.
        for instance in pool:
            for keyword in instance.keywords(lang):
                ratio = difflib.SequenceMatcher(None, target, keyword).ratio()
                if ratio > best_ratio:
                    best, best_ratio = instance, ratio
        if best_ratio >= threshold:
            return best
        return None
