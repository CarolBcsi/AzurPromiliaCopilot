"""
闪亮的硬币 on the dashboard (Dashboard.HomeCoin).

The pages say it with different care: the order board shortens 15479000 to 15m, the bar of 闪亮奇珍 shows 15.479m. So
the number is the last fine read with the income and the purchases booked since then, and the board only checks it. When
the board does not fit it any more (the player spent coins by hand), or without a fine read, it is what the board shows
at least, and HomeCoin.AtLeast says so. Live 12-30: 15479000 at 05:07 and 754103 of sales, the board said 16m.
A read that is far too high or too low is kept in HomeCoin.Doubt until another visit or another page says the same, then
that is the number, or until the board agrees with the number again. Beside a higher one the number is a lower bound.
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
# Two reads of the same page this far apart are two visits: what made one misread is gone, as the coins that come in
COIN_VISIT_MINUTES = 30
# From here on the board says 1m, 2m
MILLION = 1_000_000


def coin_plausible(last, since, coins, now):
    """
    Args:
        last (int): Coins noted before
        since (datetime | None): When a page was read last. Not when a sale was booked: that goes on beside a wrong one
        coins (int): Read now
        now (datetime):

    Returns:
        bool: If the read may be noted. A fall to less than a tenth is no purchase of these tasks (806482 -> 1 on
            12-22), a rise by many millions no income (14m read as 114m while the coins of an order came in, 12-30);
            once no page was believed for a day the new one is taken, the player spends and sells too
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
        int: How much more than that there may be: two steps of a number that was shortened, one if it said 1m, 0 of a
            whole number
    """
    if coins == MILLION:
        return MILLION
    if coins > MILLION:
        return 2 * MILLION
    return 0 if coins % 1000 else 20_000


def coins_shown(coins):
    """
    Args:
        coins (int): On the dashboard

    Returns:
        int: What CoinOcr reads of a page with so many coins. A walk that ends at such a page is decided by it
    """
    if coins < MILLION:
        return coins
    return max(coins // MILLION - 1, 1) * MILLION


def coins_fit(config, coins):
    """
    Returns:
        bool: If the board agrees with the number on the dashboard
    """
    return 0 <= config.HomeCoin.Value - coins <= max(coin_room(coins) - 1, 0)


def _note(config, coins, least):
    with config.batch_set():
        config.HomeCoin.set(coins)
        config.HomeCoin.AtLeast = least
    logger.attr('HomeCoins', f'{"at least " if least else ""}{coins}')


def _rounded(coins):
    """
    Returns:
        int: CoinOcr says 1000001 for 2m, for the player that is a million
    """
    return coins // 1000 * 1000 if coins > MILLION else coins


def _seen(config, exact=False):
    """A read of a page was right: the doubt is over. The hours of coin_plausible() count from here, not from a sale"""
    last = config.HomeCoin
    with config.batch_set():
        last.Read = last.Time = getnow()
        if last.Doubt and last.DoubtExact and exact:
            last.AtLeast = False
        last.Doubt = 0


def _believe(config, coins, page):
    """
    Args:
        config (Config):
        coins (int):
        page (str): 'board', 'shop', 'totem'

    Returns:
        bool: If the read is plausible, or one on another visit or another page said the same
    """
    last, now = config.HomeCoin, getnow()
    if coin_plausible(last.Value, last.Read, coins, now):
        return True
    # A few coins are what is left of a number that was cut off, on every visit (12-18 to 12-21): only the day counts
    if coins > last.Value or coins >= COIN_DROP_FROM:
        near = 2 * MILLION if min(coins, last.Doubt) >= MILLION else 100_000
        if last.Doubt and abs(coins - last.Doubt) <= near:
            if page != last.DoubtPage or (now - last.DoubtTime).total_seconds() >= COIN_VISIT_MINUTES * 60:
                logger.info(f'Home coin {last.Value} -> {coins}, {last.DoubtPage} said {last.Doubt} before')
                return True
        else:
            with config.batch_set():
                if not last.Doubt:
                    last.DoubtExact = not last.AtLeast
                last.Doubt, last.DoubtPage, last.DoubtTime = coins, page, now
                if coins > last.Value:
                    # There may be more than this
                    last.AtLeast = True
    logger.warning(f'Home coin {last.Value} -> {coins} is no read to trust, not noted')
    return False


def coins_seen(config, coins, page='board'):
    """
    Args:
        config (Config):
        coins (int): CoinOcr of a page that shortens it, at least so many
        page (str): 'board', 'totem'

    Returns:
        bool: If the read is plausible
    """
    if not _believe(config, coins, page):
        return False
    last = config.HomeCoin
    if coins_fit(config, coins) and (not last.AtLeast or last.Doubt and last.DoubtExact):
        # The finer number stays, it was seen to be right now. A higher one that was not noted was a misread
        _seen(config, exact=True)
    else:
        _note(config, _rounded(coins), least=coin_room(coins) > 0)
        _seen(config)
    return True


def coins_counted(config, coins):
    """
    Args:
        config (Config):
        coins (int): The bar of 闪亮奇珍, to the thousand
    """
    if _believe(config, coins, 'shop'):
        _note(config, coins, least=False)
        _seen(config)


def _book(config, change, least):
    last = config.HomeCoin
    if last.Doubt:
        last.Doubt = max(last.Doubt + change, 1)
    _note(config, max(last.Value + change, 0), least=least)


def coins_earned(config, amount, seen=0):
    """
    Args:
        config (Config):
        amount (int | None): What an order or a sale paid, None if nobody read it
        seen (int): The board after it
    """
    last = config.HomeCoin
    if amount is None:
        # Unknown for good, also if the doubt turns out to be a misread
        last.DoubtExact = False
        _note(config, max(last.Value, _rounded(seen)), least=True)
    elif amount:
        _book(config, amount, last.AtLeast)


def coins_spent(config, amount):
    if amount:
        _book(config, -amount, config.HomeCoin.AtLeast)
