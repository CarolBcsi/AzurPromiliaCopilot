"""
Gift codes published for everyone, kept by hand (APC never fetches codes): the code, the client it belongs to, when it
stops working, what it gives and where it was published. Redeem submits those of the connected client that are still
valid and not in the player's record (setting PublicCodes), each once per account.

Add a code only with its source. Delete a line some time after its end, the record of the player keeps the result.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# The CN server and the JP server both run on UTC+8 days, a published time is in the time of its own country
UTC_OFFSET = {'cn': 8, 'jp': 9}


@dataclass(frozen=True)
class PublicCode:
    code: str
    # Client, module.base.lang.game_lang()
    lang: str
    # Last minute it works, in the time of the country, "" if no end was published
    until: str
    reward: str
    source: str

    def expired(self, now):
        """
        Args:
            now (datetime): With a timezone
        """
        if not self.until:
            return False
        end = datetime.strptime(self.until, '%Y-%m-%d %H:%M')
        return now > end.replace(tzinfo=timezone(timedelta(hours=UTC_OFFSET[self.lang]))) + timedelta(seconds=59)


LAUNCH_END = '2026-12-31 23:59'
LAUNCH_GUIDE = 'https://www.sohu.com/a/1107519129_122598898'
LAUNCH_POST = 'https://www.taptap.cn/moment/874938223841775594'
WEGAME = 'https://www.wegame.com.cn/act/wegame/lsxyly202611132l27qglwdkrw/'
CHANNEL_REWARD = '珍贵星结卡 x5, 尤尼 x8000'
GENERAL_REWARD = '秘虹晶 x50'

PUBLIC_CODES = (
    # Launch of the CN server, one code per channel, every account may use all of them
    PublicCode('LSXYWEGAME1126', 'cn', LAUNCH_END, CHANNEL_REWARD, WEGAME),
    PublicCode('LSXYTAP1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYBILIBILI1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYHYKB1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYXIAOMI1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXY43991126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYDOUYIN1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYHUAWEI1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYLIANXIANG1126', 'cn', LAUNCH_END, CHANNEL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXY520', 'cn', LAUNCH_END, GENERAL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYFULI', 'cn', LAUNCH_END, GENERAL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYGONGCE', 'cn', LAUNCH_END, GENERAL_REWARD, LAUNCH_GUIDE),
    PublicCode('LSXYLIBAO', 'cn', LAUNCH_END, GENERAL_REWARD, LAUNCH_GUIDE),
    # Redeemed on 12-22, neither the end nor the reward was published
    PublicCode('LSXY1126', 'cn', '', '', LAUNCH_POST),
    PublicCode('LSXY999', 'cn', '', '', LAUNCH_POST),
)


def public_codes(lang, now):
    """
    Args:
        lang (str): Client, 'cn' or 'jp'
        now (datetime): With a timezone

    Returns:
        list[str]: Public codes of the client that still work, the ones that end first in front
    """
    codes = [c for c in PUBLIC_CODES if c.lang == lang and not c.expired(now)]
    codes.sort(key=lambda c: c.until or '9999')
    return [c.code for c in codes]
