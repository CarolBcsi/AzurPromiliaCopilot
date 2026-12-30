"""
闪亮的硬币 on the dashboard (Dashboard.HomeCoin).

The pages say it with different care: the order board shortens 15479000 to 15m, the bar of 闪亮奇珍 shows 15.479m. So
the number is the last fine read with the income and the purchases booked since then, and the board only checks it. When
the board does not fit it any more (the player spent coins by hand), or without a fine read, it is what the board shows
at least, and HomeCoin.AtLeast says so. Live 12-30: 15479000 at 05:07 and 754103 of sales, the board said 16m.
"""
from alasio.base.timer import getnow
from alasio.logger import logger

# A balance below this part of the last one is a misread, see coin_plausible(). From a small balance, below this many
# coins, a purchase may take that much
COIN_DROP = 0.1
COIN_DROP_FROM = 20000
# More than this at once comes from no sale or order of a visit (the most seen live is 1.6 million)
COIN_RISE = 5_000_000
COIN_DOUBT_HOURS = 24


def coin_plausible(last, since, coins, now):
    """
    Args:
        last (int): Coins noted before
        since (datetime | None): When
        coins (int): Read now
        now (datetime):

    Returns:
        bool: If the read may be noted. A fall to less than a tenth is no purchase of these tasks (806482 -> 1 on
            12-22), a rise by many millions no income (14m read as 114m while the coins of an order came in, 12-30);
            once the old value is a day old the new one is taken, the player spends and sells too
    """
    if coins <= 0:
        return False
    if since is None or (now - since).total_seconds() > COIN_DOUBT_HOURS * 3600:
        return True
    if coins - last > COIN_RISE:
        return False
    return last < COIN_DROP_FROM or coins >= last * COIN_DROP


def coin_room(coins):
    """
    Args:
        coins (int): CoinOcr, one step of the shown digits less than what the page says

    Returns:
        int: How much more than that there may be: two steps of a number that was shortened, 0 of a whole one
    """
    if coins >= 1_000_000:
        return 2_000_000
    return 0 if coins % 1000 else 20_000


def coins_fit(config, coins):
    """
    Returns:
        bool: If the board agrees with the number on the dashboard
    """
    return 0 <= config.HomeCoin.Value - coins <= coin_room(coins)


def _note(config, coins, least):
    with config.batch_set():
        config.HomeCoin.set(coins)
        config.HomeCoin.AtLeast = least
    logger.attr('HomeCoins', f'{"at least " if least else ""}{coins}')


def _plausible(config, coins):
    last = config.HomeCoin
    if coin_plausible(last.Value, last.Time, coins, getnow()):
        return True
    logger.warning(f'Home coin {last.Value} -> {coins} is no read to trust, not noted')
    return False


def coins_seen(config, coins):
    """
    Args:
        config (Config):
        coins (int): CoinOcr of the order board, at least so many

    Returns:
        bool: If the read is plausible
    """
    if not _plausible(config, coins):
        return False
    if coins_fit(config, coins) and not config.HomeCoin.AtLeast:
        # The finer number stays, it was seen to be right now
        config.HomeCoin.Time = getnow()
    else:
        _note(config, coins, least=coin_room(coins) > 0)
    return True


def coins_counted(config, coins):
    """
    Args:
        config (Config):
        coins (int): The bar of 闪亮奇珍, to the thousand
    """
    if _plausible(config, coins):
        _note(config, coins, least=False)


def coins_earned(config, amount, seen=0):
    """
    Args:
        config (Config):
        amount (int | None): What an order or a sale paid, None if nobody read it
        seen (int): The board after it
    """
    last = config.HomeCoin
    if amount is None:
        _note(config, max(last.Value, seen), least=True)
    elif amount:
        _note(config, last.Value + amount, least=last.AtLeast)


def coins_spent(config, amount):
    last = config.HomeCoin
    if amount:
        _note(config, max(last.Value - amount, 0), least=last.AtLeast)
