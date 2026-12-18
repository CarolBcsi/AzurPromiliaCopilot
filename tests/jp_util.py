"""Helpers of the JP golden tests: a JP frame matches its JP templates and none of the CN ones."""
import pytest

from module.base.lang import set_game_lang


@pytest.fixture
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


def jp_only(main, *assets):
    """
    Args:
        main: The module of the test, on a JP frame, in JP mode
        *assets: Assets of the frame

    Returns:
        bool: If every asset matches the frame in JP mode and none in CN mode
    """
    hits = [main.appear(asset) for asset in assets]
    set_game_lang('cn')
    try:
        misses = [not main.appear(asset) for asset in assets]
    finally:
        set_game_lang('jp')
    for asset, hit, miss in zip(assets, hits, misses):
        assert hit, f'{asset} does not match in JP mode'
        assert miss, f'{asset} matches in CN mode'
    return True
