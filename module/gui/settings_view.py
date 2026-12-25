"""
Settings that mean nothing on this computer or for a config are left out of its page. Found by the backend of Alasio
through module/gui/api.py, deploy/patches/0033.
"""
from alasio.ext import env

# The page, the card and the groups in it for opening an emulator, module/device/emulator.py
PAGE, CARD, GROUPS = 'alas', 'card-Alas-Emulator', ('EmulatorStart', 'EmulatorInfo')


def settings_view(config_name, nav_name, view):
    """
    Args:
        config_name (str):
        nav_name (str):
        view (dict): card.group.arg to what is shown of it, with its value

    Returns:
        dict: Without the emulator to open for the cloud game, Docker, and where APC knows no emulator
    """
    card = view.get(CARD) if nav_name == PAGE else None
    if not card:
        return view
    platform = view.get('card-Alas-Game', {}).get('Game', {}).get('Platform', {}).get('value', 'android')
    if env.WINDOWS and platform == 'android':
        return view
    return {**view, CARD: {group: args for group, args in card.items() if group not in GROUPS}}


# The page is sent again when one of them is set
settings_view.depends = {('Alas', 'Game', 'Platform')}
