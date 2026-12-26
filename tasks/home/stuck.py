"""
The chores of the Home task that got stuck: Home goes on without one (Home.chore()), and the player is told when it is
the same one visit after visit.
"""
from module import notify
from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from module.config.texts import player_lang, setting_name, words

# Visits in a row a chore gets stuck on before the player is told
STUCK_VISITS = 3
# Method of the chore -> (group, arg) of its name in the settings
CHORE_NAMES = {
    'collect_all': ('HomeCollect', '_info'),
    'feed': ('HomeFeed', '_info'),
    'labour': ('HomeLabour', '_info'),
    'labour_watch': ('HomeLabour', '_info'),
    'ranch': ('HomeRanch', '_info'),
    'construct': ('HomeBuild', '_info'),
    'farm': ('HomeFarm', '_info'),
    'tech': ('HomeTech', '_info'),
    'totem_buy': ('HomeTotem', '_info'),
    'forge': ('HomeForge', '_info'),
    'order_submit_all': ('HomeOrder', '_info'),
    'sell_guide_goods': ('Home', 'SellBoosted'),
    'home_walks': ('HomeBuild', '_info'),
}


class HomeStuck:
    """config/<config>.home_stuck.json: method of the chore -> [visits in a row it got stuck on, day of the last]"""

    def __init__(self, file):
        self.file = file
        data = file.load() if file.exists() else {}
        self.visits = {name: data[name] for name in CHORE_NAMES if data.get(name)}

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'home_stuck'))

    def note(self, chore, stuck):
        """
        Args:
            chore (str): Method that ran on this visit
            stuck (bool): If it got stuck, else its row ends
        """
        if stuck:
            self.visits[chore] = [self.visits.get(chore, [0])[0] + 1, server_day()]
        elif self.visits.pop(chore, None) is None:
            return
        self.file.save(self.visits)


def tell_home_stuck(config, history):
    """
    Tell the player of each chore that got stuck on STUCK_VISITS visits in a row, once a game day while it goes on. One
    that did not run today says nothing new: the player may have switched it off because of the message.

    Args:
        config (Config):
        history (DayHistory):
    """
    lang = player_lang(config)
    for chore, (visits, day) in HomeStuck.for_config(config).visits.items():
        if visits < STUCK_VISITS or day != server_day():
            continue
        name = setting_name(*CHORE_NAMES[chore], lang)
        title = words(lang, f'家园的「{name}」连续 {visits} 次卡住',
                      f'Homestead: "{name}" got stuck {visits} times in a row',
                      f'農園の「{name}」が{visits}回続けて止まりました')
        lines = [
            words(lang, '每次只跳过这一项，其他家园任务照常做，下次还会再试',
                  'Only this one is left out, the rest of the homestead goes on and the next visit tries it again',
                  'この項目だけを飛ばし、ほかの農園の作業は続けます。次の訪問でもう一度試します'),
            words(lang, '怎么办：打开游戏到那里看看，有没见过的弹窗就关掉。还是卡的话，'
                        '在「实用工具 → 生成反馈包」里打包日志，发到 GitHub issue',
                  'What to do: look there in the game and close any popup you find. If it still gets stuck, pack the '
                  'logs with Tools > Feedback Pack and post them in a GitHub issue',
                  '対処：ゲームでその場所を開き、見慣れないポップアップがあれば閉じてください。それでも止まる場合は、'
                  'ツールの「フィードバックパック生成」でログをまとめ、GitHub issue に送ってください'),
        ]
        history.tell(f'home_stuck_{chore}', lambda: notify.send(config, 'need_you', title, lines))
