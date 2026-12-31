"""
The daily report in words, 今日收获: what a game day brought and what stayed undone, with the reason. From the rows of
module/history.py and the records the tasks keep, it looks at nothing on the screen.
"""
from collections import Counter
from datetime import datetime, timedelta

from alasio.base.timer import getnow

from module.base.server_day import SERVER_TZ, server_day
from module.config.config_file import ConfigFile
from module.config.texts import game_name, setting_name, task_name
from module.explain import explain
from module.history import DayHistory, day_start, is_bound
from module.notify import text
from module.pause import RESTART_TASKS, PauseRecord

# Hours after the reset in which the report is still about the day before
MORNING = 8
# Activity points of a day and of a week
POINTS = 100
# WEEKLY_SALE_CAP of tasks/home/sale.py, and the part of it from which the report says that the week is nearly full
SALE_CAP = 10_000_000
SALE_NEAR = 0.8
# Counter of module.history.COUNTERS -> how the report says it
GAIN_TEXT = {
    'dungeon': ('日常委托 {} 次', '{} commissions', 'デイリー依頼 {} 回'),
    'crisis': ('危机讨伐 {} 次', '{} crisis fights', '危機討伐 {} 回'),
    'boss': ('野外头目 {} 只', '{} field elites', 'フィールドボス {} 体'),
    'order': ('家园订单 {} 笔', '{} home orders', '農園のオーダー {} 件'),
    'forge': ('打造装备 {} 件', '{} pieces forged', '装備の製作 {} 個'),
    'kibo': ('收服奇波 {} 只', '{} kibo caught', 'キボの捕獲 {} 体'),
    'duel': ('奇波对决 {} 场', '{} kibo duels', 'キボファイト {} 戦'),
    'particle': ('元素微粒 {}', '{} particles', '元素の微粒子 {}'),
    'ticket': ('抽卡券 {} 张', '{} gacha tickets', 'ガチャ券 {} 枚'),
    'egg': ('奇波蛋 {} 个', '{} kibo eggs', 'キボの卵 {} 個'),
    'shiny_seen': ('遇到异色 {} 只', '{} shinies met', '異彩のキボに遭遇 {} 体'),
    'shiny_caught': ('收服异色 {} 只', '{} shinies caught', '異彩のキボを捕獲 {} 体'),
    'potion': ('用掉体力药 {} 瓶', '{} stamina potions used', 'スタミナ回復薬を使用 {} 本'),
}
AMOUNT_TEXT = {'uni': ('尤尼', 'Uni', 'ユニ'), 'coin': ('闪亮的硬币', 'Shiny coins', '輝くコイン'),
               'crystal': ('秘虹晶', 'Crystals', '秘虹晶')}
# Why a side quest that opens a region level of the duels is not played by APC (DuelRecord.left)
DUEL_LEFT = {
    'unstarted': ('任务页里还没有它', 'not in the quest log yet', 'クエスト画面にまだありません'),
    'other': ('要先由你做完支线「奇波对决地区等级」：找忒拉拉了解奇波对决并领取奖励，之后 APC 会去打',
              'finish the side quest 奇波对决地区等级 yourself first: talk to 忒拉拉 about duels and collect '
              'her reward, then APC plays it',
              '先にサブクエスト「キボファイトエリアレベル」をご自身で完了してください。'
              'テララからキボファイトの話を聞いて報酬を受け取ると、その後は APC が進めます'),
    'choice': ('对话里有需要你选的回答', 'its dialogue has an answer for you to choose',
               '会話にご自身で選ぶ選択肢があります'),
    'unknown': ('中途出现不认识的页面，请手动完成', 'a page came up that APC does not know, play it by hand',
                '途中で知らない画面が出ました。手動で完了してください'),
}
# Why a step of a side quest waits for the player (SideQuestSkipStore), any other reason is tried again the next day
QUEST_WAITS = {
    'items': ('背包里缺要交的物品', 'items to hand in are missing', '納品するアイテムが足りません'),
    'choose_item': ('要选交哪件物品', 'you choose what to hand in', '納品するアイテムを選ぶ必要があります'),
    'gather_or_craft_item': ('要先采集或制作物品', 'items to gather or craft first', '先に採集または製作が必要です'),
    'craft': ('要先制作物品', 'items to craft first', '先に製作が必要です'),
    'photo_minigame': ('要拍照', 'a photo', '写真撮影があります'),
    'minigame': ('小游戏', 'a minigame', 'ミニゲームがあります'),
    'kibo_duel': ('奇波对决', 'a kibo duel', 'キボファイトがあります'),
    'kibo_skill': ('要用奇波的能力', 'the ability of a kibo', 'キボの能力を使います'),
    'story_dungeon': ('剧情副本', 'a story dungeon', 'ストーリーのステージがあります'),
    'indoor_multifloor': ('要在室内走动', 'a way indoors', '屋内の移動があります'),
    'homestead_condition': ('要在家园完成', 'something at the homestead', '農園での作業があります'),
    'level': ('星识等级不够', 'the player level is too low', '星識レベルが足りません'),
    'level_gate': ('星识等级不够', 'the player level is too low', '星識レベルが足りません'),
    'fight': ('战斗打不过', 'the fight was lost', '戦闘に勝てませんでした'),
    'gated': ('地区还没有开放', 'the area is not open yet', 'エリアがまだ開放されていません'),
    'choice': ('有需要你做的选择', 'a choice for you', 'ご自身で選ぶ選択肢があります'),
}
QUESTS = 5
# Why a station of the homestead stood still, config/<config>.home_loop.json
STATION_TEXT = {
    'food': ('缺饲料', 'no food', '飼料不足'), 'seed': ('缺种子', 'no seeds', '種不足'),
    'worker': ('缺人手', 'no worker', '人手不足'),
    'material': ('缺材料', 'no material', '素材不足'), 'row': ('没有空位', 'no free row', '空き枠なし'),
    'order': ('没有订单', 'no order', 'オーダーなし'),
    'egg': ('缺奇波蛋', 'no eggs', '卵不足'), 'card': ('缺奇波卡', 'no kibo cards', 'キボカード不足'),
    'not_visited': ('没来得及去收', 'not visited in time', '受け取りに行けませんでした'),
    'not_started': ('去过但没有开工', 'visited, nothing was started', '訪問しましたが開始しませんでした'),
}
STATIONS = 3


def _level(row, name):
    """
    Returns:
        str: '100/100', '' if the day never read it
    """
    value = row['level'].get(name)
    if not value:
        return ''
    return f'{value[0]}/{POINTS}' if name in ('daily', 'weekly') else '/'.join(str(v) for v in value)


def _crisis_notes(notes, lang):
    """
    Args:
        notes (dict): Of today, see tasks/crisis/key_record.py
        lang (str):

    Returns:
        list[str]:
    """
    out = []
    price = notes.get('price')
    if price:
        name = game_name(price['stage'], lang)
        out.append(text(lang, f'危机讨伐：「{name}」的卡片上显示要 {price["shown"]} 把钥石，'
                              f'应该是 {price["cost"]} 把，为了不多花没有打，下次再看',
                        f'Crisis: the card of "{name}" shows a price of {price["shown"]} keys, not {price["cost"]}. It '
                        f'was not fought so as not to overspend, the next visit looks again',
                        f'危機討伐：「{name}」の表示価格が鍵 {price["shown"]} 個で、'
                        f'本来の {price["cost"]} 個と違います。'
                        '使いすぎを防ぐため挑戦していません。次回もう一度確認します'))
    unpaid = notes.get('unpaid')
    if unpaid:
        name = game_name(unpaid['stage'], lang)
        out.append(text(lang, f'危机讨伐：「{name}」打赢后没有出现宝箱，晶钥石也没有减少（还是 {unpaid["keys"]}），'
                              '不确定奖励有没有发，当时没有再打常规关卡，下次照常',
                        f'Crisis: "{name}" was won without a chest and with as many 晶钥石 as before '
                        f'({unpaid["keys"]}). It is not known if the reward was paid. No more regular stages in that '
                        f'visit, the next one goes on as usual',
                        f'危機討伐：「{name}」に勝利しましたが宝箱が出ず、{game_name("晶钥石", lang)}も減っていません'
                        f'（{unpaid["keys"]} 個のまま）。報酬が支払われたかは不明です。その回は通常ステージに'
                        '挑戦していません。次回は通常どおりです'))
    return out


def _side_file(config, name, folder=None):
    file = ConfigFile(config, name, folder=folder)
    return file.load() if file.exists() else {}


def _clock(when):
    return when.astimezone().strftime('%m-%d %H:%M')


def undone(config, row, lang, current=True, folder=None, now=None):
    """
    What the day did not finish, each with its reason.

    Args:
        config (Config):
        row (dict): A day of DayHistory
        lang (str):
        current (bool): If the day is still running, tasks may wait for their turn then
        folder (str): Where the configs are

    Returns:
        list[str]:
    """
    now = now or getnow()
    out = []
    # The points, and the quests behind them
    sunday = day_start(row['day']).weekday() == 6
    for tab, zh, en, ja in (('daily', '日常活跃', 'Daily activity', 'デイリー活躍度'),
                            ('weekly', '周常活跃', 'Weekly activity', 'ウィークリー活躍度')):
        points = row['level'].get(tab)
        if tab == 'weekly' and not sunday:
            continue
        if points is None:
            if tab == 'daily':
                out.append(text(lang, '日常活跃：还没有读到（「每日活跃」没有跑完）',
                                'Daily activity: not read yet (the task Daily Activity did not finish)',
                                'デイリー活躍度：まだ確認できていません（タスク「デイリークエスト・活躍度」'
                                'が最後まで動いていません）'))
            continue
        if points[0] < POINTS:
            quests = '、'.join(f'{title} {cur}/{total}' for title, cur, total in row['quests'].get(tab, [])[:6])
            left = text(lang, f'，还差：{quests}', f', left: {quests}', f'、残り：{quests}') if quests else ''
            out.append(text(lang, f'{zh} {points[0]}/{POINTS}{left}', f'{en} {points[0]}/{POINTS}{left}',
                            f'{ja} {points[0]}/{POINTS}{left}'))
    remnant = row['level'].get('remnant')
    if sunday and remnant and remnant[0] > 0:
        out.append(text(lang, f'往厄残影这周还有 {remnant[0]} 次没打',
                        f'{remnant[0]} weekly boss rewards of this week left',
                        f'今週の災厄の残影は残り{remnant[0]}回です'))

    # Tasks that failed, and rest or wait for the next try
    paused = {e.task: e for e in PauseRecord(config, folder=folder).active(now)}
    for task, entry in paused.items():
        reason = explain(entry.reason).title(lang)
        out.append(text(lang, f'{task_name(task)}：{reason}，{_clock(entry.until)} 再试',
                        f'{task_name(task, lang)}: {reason}, tried again at {_clock(entry.until)}',
                        f'{task_name(task, lang)}：{reason}、{_clock(entry.until)} に再試行します'))
    for task, entry in row['tasks'].items():
        if entry['error'] and task not in paused and task not in RESTART_TASKS:
            reason = explain(entry['error']).title(lang)
            out.append(f'{task_name(task, lang)}{text(lang, "：", ": ", "：")}{reason}')
    if current:
        waiting = [task_name(task, lang) for task in config.get_all_tasks()
                   if task not in paused and task not in RESTART_TASKS and task not in row['tasks']
                   and _due(config, task, now)]
        if waiting:
            names = text(lang, '、', ', ', '、').join(waiting)
            out.append(text(lang, f'今天还没轮到：{names}', f'Not run yet today: {names}',
                            f'今日まだ実行していないタスク：{names}'))

    # What waits for the player
    box = row['level'].get('box')
    if box and len(box) == 2 and box[0] >= box[1]:
        full = explain('kibo_box_full')
        out.append(f'{full.title(lang)}{text(lang, "：", ": ", "：")}{full.step(lang)}')
    blocked = [game_name(str(name), lang) for name in _side_file(config, 'duel', folder).get('blocked') or []]
    if blocked:
        names = text(lang, '、', ', ', '、').join(blocked)
        out.append(text(lang, f'奇波对决打不过：{names}，手动打赢后才能继续提升',
                        f'Kibo duel lost against {names}, beat them by hand to go on',
                        f'キボファイトで勝てません：{names}。手動で勝つと先に進めます'))
    duel = _side_file(config, 'duel', folder)
    quests = [game_name(str(name), lang) for name in duel.get('quests') or []]
    if quests:
        names = text(lang, '、', ', ', '、').join(quests)
        # Why APC does not play it, of the last one left
        left = max((v for v in (duel.get('left') or {}).values() if v[1] in DUEL_LEFT), default=None)
        why = DUEL_LEFT.get(left[1]) if left else None
        out.append(text(lang, f'奇波对决：完成支线任务「{names}」后开放下一地区等级{f"（{why[0]}）" if why else ""}',
                        f'Kibo duel: the next region level opens with the side quest {names}'
                        f'{f" ({why[1]})" if why else ""}',
                        f'キボファイト：サブクエスト「{names}」'
                        f'を完了すると次のエリアレベルが開放されます{f"（{why[2]}）" if why else ""}'))
    out += _loose_gear(config, _side_file(config, 'grow', folder), row['day'], lang)
    out += _refused_gear(_side_file(config, 'grow', folder), row['day'], lang)
    out += _ready_kibo(_side_file(config, 'grow', folder), _side_file(config, 'team', folder), row['day'], lang)
    out += _side_quests(_side_file(config, 'side_story', folder), row['day'], lang)
    out += _events(config, _side_file(config, 'events', folder).get('events') or {}, row['day'], lang, now)
    out += _event_waits(config, _side_file(config, 'event_waits', folder).get('tabs') or {}, row['day'], lang, now)
    unproven = (_side_file(config, 'tiers', folder).get('unproven') or {}).get('crisis') or {}
    if unproven.get('day') == row['day'] and unproven.get('stages'):
        names = '、'.join(f'「{game_name(name, lang)}」' for name in unproven['stages'])
        out.append(text(lang, f'危机讨伐：自动选关跳过了{names}，几处敌人之间的路还没有实战走通过，想打请手动指定关卡',
                        f'Crisis: auto left out {names}, no fight has walked the way between the waves yet. '
                        f'Choose the stage by hand to try it',
                        f'危機討伐：自動選択では{names}を飛ばしました。敵の間の移動がまだ実戦で確認できていません。'
                        '挑戦する場合はステージを手動で指定してください'))
    keys = _side_file(config, 'crisis_settlement', folder)
    if keys.get('day') == row['day'] and keys.get('paused') is not None:
        out.append(text(lang, f'危机讨伐：有一场战斗中断，晶钥石数量对不上'
                              f'（打之前 {keys["keys"]}，现在 {keys["paused"]}），为了不多花，这天没有再打常规关卡，'
                              '第二天照常',
                        f'Crisis: a fight was cut off and the 晶钥石 do not add up ({keys["keys"]} before it, '
                        f'{keys["paused"]} now). No more regular stages that day so as not to overspend, the next day '
                        f'goes on as usual',
                        f'危機討伐：戦闘が中断され、{game_name("晶钥石", lang)}の数が合いません'
                        f'（戦闘前 {keys["keys"]}、現在 {keys["paused"]}）。'
                        '使いすぎを防ぐため、この日は通常ステージに挑戦しません。翌日は通常どおりです'))
    notes = keys.get('notes') or {}
    if notes.get('day') == row['day']:
        out += _crisis_notes(notes, lang)
    out += _stations(_side_file(config, 'home_loop', folder), row['day'], lang)
    return out


def _ready_kibo(data, team, day, lang):
    """
    Kibo of TeamSet's leveling queue that have reached the level of the kibo a team member carries: only a run of
    TeamSet, a tool the player starts, swaps them

    Args:
        data (dict): config/<config>.grow.json, of the last Grow run. `kibo` is of Grow.kibo_ready()
        team (dict): config/<config>.team.json, `kibo_targets` is the queue now, without those swapped since
        day (str): Of the report

    Returns:
        list[str]:
    """
    if server_day(int(data.get('time') or 0)) < day:
        return []
    queue = {(row.get('member'), row.get('kibo')) for row in team.get('kibo_targets') or []}

    def name(row, key):
        return game_name(row[key], lang)

    return [text(lang, f'给{row["member"]}准备的{row["kibo"]}已经升到 Lv{row["level"]}，可以换下{row["current"]}了：'
                       f'在工具「编队配置」里选「只换奇波」运行一次',
                 f'{row["kibo"]} for {row["member"]} is Lv{row["level"]} now and can replace {row["current"]}: '
                 f'run Team Setup once with "Kibo only"',
                 f'{name(row, "member")}用の{name(row, "kibo")}が Lv{row["level"]} になり、{name(row, "current")}'
                 'と交代できます。ツール「チーム編成」で「キボのみ変更」を選んで1回実行してください')
            for row in data.get('kibo') or [] if (row['member'], row['kibo']) in queue]


def _loose_gear(config, data, day, lang):
    """
    Pieces the gear plans of the team name that lie in the bag or are worn outside the team, and what they would do

    Args:
        config (Config):
        data (dict): config/<config>.grow.json, of the last Grow run. `loose` is of GrowWear.gear_left()
        day (str): Of the report

    Returns:
        list[str]:
    """
    loose = data.get('loose') or {}
    outside = loose.get('outside') or {}
    if not (loose.get('pieces') or outside) or server_day(int(data.get('time') or 0)) < day:
        return []

    def listed(names):
        return text(lang, '、', ', ', '、').join(game_name(name, lang) for name in names)

    def does(note):
        """全队伤害约 ×1.02，源千代生命 ×0.61"""
        who = game_name(note['who'], lang)
        out = text(lang, f'全队伤害约 ×{note["damage"]:.2f}', f'squad damage about x{note["damage"]:.2f}',
                   f'チームの総ダメージ約×{note["damage"]:.2f}')
        if note['hp'] < 0.99:
            out += text(lang, f'，{note["who"]}生命 ×{note["hp"]:.2f}', f', HP of {note["who"]} x{note["hp"]:.2f}',
                        f'、{who}の HP ×{note["hp"]:.2f}')
        return out

    wear = config.cross_get('Grow', 'Grow', 'GearEquip', '') == 'plan'

    def whose(pieces):
        """源千代：暗华缭乱、散月之华；兰香子：汹潮"""
        return text(lang, '；', '; ', '；').join(
            f'{game_name(name, lang)}{text(lang, "：", ": ", "：")}{listed(own)}' for name, own in pieces.items())

    out = ''
    if outside:
        names = whose(outside['pieces'])
        out += text(lang, f'规划的装备正被队伍以外的角色穿着（{names}）',
                    f'Planned gear is worn by a character outside the team ({names})',
                    f'計画の装備をチーム外のキャラが着けています（{names}）')
        if outside.get('better'):
            out += text(lang, f'，按计算换过来后{does(outside["better"])}；',
                        f'; by calculation, with it on the team: {does(outside["better"])}. ',
                        f'。計算ではチームに回すと{does(outside["better"])}；')
            if wear and config.cross_get('Grow', 'Grow', 'GearOutside', '') == 'take':
                # GrowWear leaves only those
                out += text(lang, '有两名角色穿着一样的，分不清该换谁的，请手动换',
                            'Two characters wear one alike, please choose whose to swap by hand',
                            '同じ装備を着けたキャラが2人いて見分けられないため、手動で交換してください')
            elif wear:
                out += text(lang, '可以手动换，或把养成的「规划装备被队外角色穿着时」改为「换给队伍」',
                            'Swap it by hand, or set "Planned gear worn outside the team" of Growth to "Give it to the '
                            'team"',
                            '手動で交換するか、キャラ・キボ育成の「チーム外のキャラが推奨装備を着けている時」'
                            'を「チームに回す」にしてください')
            else:
                out += text(lang, '可以手动换', 'Swap it by hand', '手動で交換できます')
        out += text(lang, '。', '. ', '。')
    if loose.get('pieces'):
        names = whose(loose['pieces'])
        out += text(lang, f'背包里有规划的装备没穿（{names}）。', f'Planned gear lies in the bag ({names}). ',
                    f'計画の装備がバッグにあります（{names}）。')
    better, whole, after = loose.get('better'), loose.get('whole'), loose.get('next')
    if better:
        out += text(lang, f'按计算换上{listed(better["pieces"])}后{does(better)}，',
                    f'By calculation, with {listed(better["pieces"])} on: {does(better)}. ',
                    f'計算では{listed(better["pieces"])}を装備すると{does(better)}。')
        if not wear:
            out += text(lang, '可以手动换上，或把养成的「一键装备」改为「按规划穿戴」',
                        'Put it on by hand, or set 一键装备 of Growth to "Wear the plan"',
                        '手動で装備するか、キャラ・キボ育成の「一括装備」を「育成計画どおりに装備」にしてください')
        elif {row['name'] for row in _given_up(data)} & set(better['pieces']):
            out += text(lang, '这次没换上', 'It was not put on this time', '今回は装備できませんでした')
        else:
            out += text(lang, '这次没换上，下次养成再试',
                        'It was not put on this time, the next Growth run tries again',
                        '今回は装備できませんでした。次の育成でもう一度試します')
        return [out]
    if whole:
        out += text(lang, f'按计算现在换上还不划算（{does(whole)}），先不换。',
                    f'By calculation it does not pay yet ({does(whole)}), so it stays off. ',
                    f'計算ではまだ装備する利点がない（{does(whole)}）ため、そのままにします。')
    if after:
        out += text(lang, f'下一步是{listed(after["pieces"])}：{does(after)}',
                    f'Next would be {listed(after["pieces"])}: {does(after)}',
                    f'次の候補は{listed(after["pieces"])}：{does(after)}')
        missing = listed([f'{game_name(name, lang)} {amount}' for name, amount in after['missing'].items()]
                         + [text(lang, f'{name}（库存还没读到）', f'{name} (stock not read yet)',
                                f'{game_name(name, lang)}（在庫は未確認）')
                            for name in after['unread']])
        if missing:
            out += text(lang, f'，还缺{missing}。手动熔炼不用的装备会全额返还它的强化材料',
                        f'; still missing: {missing}. Smelting gear you no longer use, by hand, gives back all of its '
                        f'enhancement materials',
                        f'。不足：{missing}。使わない装備を手動で精錬すると、強化素材がすべて戻ります')
    return [out.rstrip('。 ')]


def _given_up(data):
    """
    Args:
        data (dict): config/<config>.grow.json, of the last Grow run. `refused` is of GrowWear.gear_tried()

    Returns:
        list[dict]: Pieces Grow does not try to put on again with this version
    """
    from tasks.grow.feed import REFUSED_RUNS
    return [row for row in data.get('refused') or [] if row['runs'] >= REFUSED_RUNS]


def _refused_gear(data, day, lang):
    """
    Args:
        data (dict): As _given_up()
        day (str): Of the report. A piece is named on the day it was given up, and not again
        lang (str):

    Returns:
        list[str]:
    """
    return [text(lang, f'{row["name"]}没能换到{row["who"]}身上（连续 {row["runs"]} 次养成都没换成），材料先给别的装备。'
                       f'可以手动换上，APC 更新后会再试',
                 f'{row["name"]} could not be put on {row["who"]} ({row["runs"]} Growth runs in a row), its materials '
                 f'go to other gear for now. Put it on by hand, or APC tries again after its next update',
                 f'{game_name(row["name"], lang)}を{game_name(row["who"], lang)}'
                 f'に装備できませんでした（育成で{row["runs"]}回連続）。素材は先にほかの装備へ回します。'
                 '手動で装備できます。APC の更新後にもう一度試します')
            for row in _given_up(data) if row['day'] == day]


def _side_quests(data, day, lang):
    """
    Side quests that wait for the player, and those APC tries again

    Args:
        data (dict): config/<config>.side_story.json
        day (str): Of the report. The file only keeps the last day, what waited then still waits

    Returns:
        list[str]:
    """
    if (data.get('day') or '') < day:
        return []
    waits, again = [], []
    for entry in (data.get('skipped') or {}).values():
        name, why = game_name(str(entry.get('name')), lang), QUEST_WAITS.get(entry.get('reason'))
        if why:
            waits.append(f'{name}{text(lang, "（", " (", "（")}{text(lang, *why)}{text(lang, "）", ")", "）")}')
        else:
            again.append(name)
    out = []
    for names, zh, en, ja in ((waits, '支线等你来做：{}', 'Side quests that wait for you: {}',
                               'ご自身で進めるサブクエスト：{}'),
                              (again, '支线这天没有推进，第二天再试：{}',
                               'Side quests without progress, tried again the next day: {}',
                               '進まなかったサブクエスト（翌日もう一度試します）：{}')):
        if names:
            listed = text(lang, '、', ', ', '、').join(names[:QUESTS])
            if len(names) > QUESTS:
                listed += text(lang, f' 等 {len(names)} 条', f' and {len(names) - QUESTS} more',
                               f'、ほか {len(names) - QUESTS} 件')
            out.append(text(lang, zh, en, ja).format(listed))
    return out


def _events(config, records, day, lang, now):
    """
    Limited-time events that wait for the player, from the records of tasks/event

    Args:
        config (Config):
        records (dict): Event id to its record
        day (str): Of the report
        lang (str):
        now (datetime):

    Returns:
        list[str]:
    """
    from tasks.event.keywords import GameEvent
    from tasks.shop.keywords import ShopGoods
    out = []
    for ident, record in records.items():
        if record.get('end') and record['end'] <= now.timestamp():
            continue
        sim = record.get('sim') or {}
        if (sim.get('left') or '') >= day:
            name = GameEvent.find(int(ident)).text(lang)
            if sim.get('left_at'):
                out.append(text(lang, f'{name}：反复卡住，这天没有继续打，第二天接着打',
                                f'{name}: got stuck again and again, goes on the next day',
                                f'{name}：何度も止まったため、この日は中断しました。翌日続きから進めます'))
            else:
                out.append(text(lang, f'{name}：打开的页面不是这个活动，这天没有打，第二天再试',
                                f'{name}: the page that opened was not the one of this event, tried again the '
                                f'next day',
                                f'{name}：開いた画面がこのイベントのものではなかったため、この日は進めていません。'
                                '翌日もう一度試します'))
        elif (sim.get('early') or '') >= day:
            name = GameEvent.find(int(ident)).text(lang)
            if config.cross_get('EventSim', 'EventSim', 'EarlyUnlock'):
                out.append(text(lang, f'{name}：要先完成前面的剧情，APC 没有替你提前解锁，原因在日志里',
                                f'{name}: opens with the story, APC did not unlock it early, the log says why',
                                f'{name}：先にストーリーを進める必要があります。APC は早期解放していません。'
                                '理由はログにあります'))
            else:
                out.append(text(lang, f'{name}：要先完成前面的剧情；也可以在「养成活动」里打开「提前解锁活动」',
                                f'{name}: opens with the story, or with "Unlock Events Early" in Event Training Sims',
                                f'{name}：先にストーリーを進める必要があります。「育成イベント」の「イベントを早期解放」'
                                'をオンにする方法もあります'))
        out += _deliveries(int(ident), record, lang)
        if record.get('shop_locked') and config.cross_get('Shop', 'ShopEvent', 'Enable'):
            goods = text(lang, '、', ', ', '、').join(
                f'{g.text(lang)}{text(lang, "（", " (", "（")}{g.unlock_text}{text(lang, "）", ")", "）")}'
                for g in (ShopGoods.find(i) for i in record['shop_locked']))
            out.append(text(lang, f'活动商店在为还没解锁的商品留着货币：{goods}',
                            f'The event shop keeps its currency for locked goods: {goods}',
                            f'イベントショップは未解放の商品のために通貨を残しています：{goods}'))
    return out


def _handed_in(records, day, lang):
    """
    What the deliveries of the events took on that day, and what they gave

    Args:
        records (dict): Event id to its record, `handed` is of tasks/event/delivery.py
        day (str): Of the report

    Returns:
        list[str]:
    """
    from tasks.event.keywords import EventDelivery, GameEvent
    out = []
    for ident, record in records.items():
        handed = record.get('handed') or {}
        if handed.get('day') != day or not handed.get('ids'):
            continue
        rows = [EventDelivery.find(i) for i in handed['ids']]
        given, got = {}, {}
        for row in rows:
            for refs, total in ((row.items, given), (row.reward, got)):
                for table, item, amount in refs:
                    total[f'{table}:{item}'] = total.get(f'{table}:{item}', 0) + amount
        name = GameEvent.find(int(ident)).text(lang)
        days = text(lang, '、', ', ', '、').join(str(row.day) for row in rows)
        out.append(text(lang, f'{name}：交了第 {days} 份（{_items(given, lang)}），得到{_items(got, lang)}',
                        f'{name}: handed in delivery {days} ({_items(given, lang)}) for {_items(got, lang)}',
                        f'{name}：{days}回目を納品（{_items(given, lang)}）し、{_items(got, lang)}を獲得しました'))
    return out


def _deliveries(ident, record, lang):
    """
    What the deliveries of an event wait for

    Args:
        ident (int): Event id
        record (dict): `wait` is of tasks/event/delivery.py

    Returns:
        list[str]:
    """
    from tasks.event.keywords import GameEvent
    wait = record.get('wait')
    if not wait:
        return []
    until = ''
    if record.get('end'):
        clock = _clock(datetime.fromtimestamp(record['end'], tz=SERVER_TZ))
        until = text(lang, f'（{clock} 结束）', f' (ends {clock})', f'（{clock} 終了）')
    return [f'{GameEvent.find(ident).text(lang)}{until}{text(lang, "：", ": ", "：")}{delivery_waits_text(wait, lang)}']


def _items(amounts, lang):
    """
    Args:
        amounts (dict[str, int]): 'common_item:360004' to the amount
    """
    return text(lang, '、', ', ', '、').join(f'{_item(key, lang)} x{n}' for key, n in amounts.items())


# Why a delivery was not handed in, `why` of tasks/event/delivery.py. {items}: what it is about
DELIVERY_WAITS = {
    'short': ('还差 {items}', 'is short of {items}', 'は{items}が足りません'),
    'kept': ('没有交，养成规划或家园还缺 {items}',
             'is kept back, the growth plan or the homestead is short of {items}',
             'は納品していません。育成計画か農園で{items}が足りません'),
    'goods': ('要你自己交，{items} 不是家园的原材料', 'is left to you, {items} is no raw material of the homestead',
              'はご自身で納品してください。{items}は農園の素材ではありません'),
    'asked': ('要你自己交，游戏会先问你要不要交出珍惜品质的道具',
              'is left to you, the game asks before it takes items of a precious quality',
              'はご自身で納品してください。貴重な品質のアイテムを渡すか、ゲームが確認してきます'),
    'unread': ('没有交成，下次再试', 'did not go through, tried again next time',
               'は納品できませんでした。次回もう一度試します'),
}


def delivery_waits_text(wait, lang):
    """
    Args:
        wait (dict[str, dict]): EventDelivery id to {'open': bool, 'why': str, 'items': dict}, '0' for the talk before
            the first one

    Returns:
        str: 第 7 份（还没开放）还差 白糖 x5
    """
    from tasks.event.keywords import EventDelivery
    out = []
    for ident, row in wait.items():
        if row['why'] == 'talk':
            out.append(text(lang, '要先做它的活动任务，在家园说一次话',
                            'its event quest comes first, a talk in the homestead',
                            '先にイベントクエストが必要です。農園で一度会話してください'))
            continue
        number = EventDelivery.find(int(ident)).day
        closed = '' if row['open'] else text(lang, '（还没开放）', ' (not open yet)', '（まだ開放されていません）')
        why = text(lang, *DELIVERY_WAITS[row['why']]).format(items=_items(row['items'], lang))
        out.append(text(lang, f'第 {number} 份{closed}{why}', f'delivery {number}{closed} {why}',
                        f'{number}回目{closed}{why}'))
    return text(lang, '；', '; ', '；').join(out)


def event_wait_text(wait, lang, now=None):
    """
    Args:
        wait (EventWait):
        lang (str):
        now (datetime): Default now

    Returns:
        str: 栗栗花的大计划：还剩 3 天（01-05 03:59 结束）
    """
    days, until = wait.days_left(now), _clock(wait.end)
    out = text(lang, f'{wait.name(lang)}：还剩 {days} 天（{until} 结束）',
               f'{wait.name(lang)}: {days} {"day" if days == 1 else "days"} left (ends {until})',
               f'{wait.name(lang)}：残り{days}日（{until} 終了）')
    if wait.task:
        name = task_name(wait.task, lang)
        if wait.task == 'Freebies':
            # The task is on, its setting is not
            name += ' → ' + setting_name('Freebies', 'EventDelivery', lang)
        out += text(lang, f'，打开「{name}」后 APC 也会做', f', APC plays it with {name} on',
                    f'、「{name}」をオンにすると APC も進めます')
    if wait.deliveries:
        out += text(lang, '，', ', ', '、') + delivery_waits_text(wait.deliveries, lang)
    return out


def _event_waits(config, tabs, day, lang, now):
    """
    Args:
        config (Config):
        tabs (dict): config/<config>.event_waits.json, of the claim sweep of Freebies
        day (str): Of the report
        lang (str):
        now (datetime):

    Returns:
        list[str]:
    """
    from tasks.event.waiting import event_waits
    # Deliveries have their own line in _deliveries()
    waits = [wait for wait in event_waits(config, tabs, day, now) if not wait.deliveries]
    if not waits:
        return []
    listed = text(lang, '；', '; ', '；').join(event_wait_text(wait, lang, now) for wait in waits)
    return [text(lang, f'限时活动还有奖励没拿到，要你自己去做：{listed}',
                 f'Events with rewards left that wait for you: {listed}',
                 f'期間限定イベントに未獲得の報酬があります。ご自身で進めてください：{listed}')]


def _due(config, task, now):
    if task == 'DailyReport' or config.cross_get(task, 'Scheduler', 'Enable') is not True:
        return False
    next_run = config.cross_get(task, 'Scheduler', 'NextRun')
    return next_run is not None and next_run <= now


def _item(key, lang):
    """
    Args:
        key (str): 'common_item:303007', 'currency:2'
    """
    from tasks.item.keywords import resolve_item
    item = resolve_item(key)
    if item is None:
        return key
    return item.text(lang)


def _swapped(data, day, lang):
    """
    The gear Grow put on that day over something else, and why

    Args:
        data (dict): config/<config>.grow.json, `swaps` is of GrowWear.gear_swaps
        day (str): Of the report

    Returns:
        list[str]:
    """
    from tasks.grow.feed import swap_text
    return [text(lang, '换装：', 'Gear: ', '装備変更：') + swap_text(swap, lang)
            for swap in data.get('swaps') or [] if swap['day'] == day]


def _vein_waits(data, day, lang):
    """
    Kibo whose 源脉 waited that day for 源脉果 or 回响

    Args:
        data (dict): config/<config>.kibo_grow.json, `vein` is of KiboGrow.veins
        day (str): Of the report

    Returns:
        list[str]:
    """
    from tasks.kibo.keywords import KiboSpecies
    from tasks.kibo_grow.plan import vein_wait_text
    from tasks.planner.model import key_item
    return [vein_wait_text(KiboSpecies.instances[row['species']], row['stage'], row['node'],
                           {key_item(key): count for key, count in row['short']}, lang)
            for row in (data.get('vein') or {}).values()
            if row['day'] == day and row['short'] and row['species'] in KiboSpecies.instances]


def _released(data, row, lang):
    """
    What 自动放生 let go that day, and the free places after it

    Args:
        data (dict): config/<config>.kibo_box.json
        row (dict): The day

    Returns:
        list[str]:
    """
    from tasks.kibo.keywords import KiboSpecies
    gone = Counter(k.get('species_id') for k in data.get('released') or []
                   if server_day(int(k.get('time') or 0)) == row['day'])
    if not gone:
        return []
    names = []
    for ident, count in gone.most_common():
        species = KiboSpecies.instances.get(ident)
        name = species.text(lang) if species else text(lang, '未识别', 'unknown', '不明')
        names.append(f'{name} ×{count}' if count > 1 else name)
    out = text(lang, f'放生奇波 {gone.total()} 只：{"、".join(names)}',
               f'{gone.total()} kibo released: {", ".join(names)}',
               f'お別れしたキボ {gone.total()}体：{"、".join(names)}')
    box = row['level'].get('box')
    if box and len(box) == 2:
        out += text(lang, f'。奇波小屋还空 {box[1] - box[0]} 格', f'. {box[1] - box[0]} places free in the kibo house',
                    f'。キボ小屋の空きは{box[1] - box[0]}枠です')
    return [out]


def _sale_week(row, lang):
    """
    What the trading post took of the 10 million it takes in a week

    Args:
        row (dict): A day of DayHistory

    Returns:
        list[str]:
    """
    sold = (row['level'].get('sale') or [0])[0]
    if not sold:
        return []
    line = text(lang, f'本周交易站 {sold:,} / {SALE_CAP:,}', f'Trading post sales this week: {sold:,} / {SALE_CAP:,}',
                f'今週の取引所 {sold:,} / {SALE_CAP:,}')
    if sold >= SALE_CAP:
        line += text(lang, '，已经卖满，剩下的货等周一 04:00 重置后再卖',
                     ', full: the rest is sold after the reset on Monday',
                     '。上限に達しました。残りの品は月曜 05:00 のリセット後に売却します')
    elif sold >= SALE_CAP * SALE_NEAR:
        line += text(lang, f'，快满了，还能卖 {SALE_CAP - sold:,}，周一 04:00 重置',
                     f', nearly full: {SALE_CAP - sold:,} more until the reset on Monday',
                     f'。まもなく上限です。月曜 05:00 のリセットまで、あと {SALE_CAP - sold:,} 枚分売却できます')
    return [line]


def _home_income(day, lang):
    """
    What the homestead earned, beside what the plan of 家园循环模式 would have earned in the same hours. The plan is an
    average day: goods sold from stock can bring more on one day and less on the next.

    Args:
        day (dict): Of config/<config>.home_loop.json

    Returns:
        list[str]:
    """
    income, planned, hours = day.get('income') or 0, day.get('planned') or 0, day.get('hours') or 0
    if planned <= 0 or hours < 1:
        return [text(lang, f'家园收入：{income:,} 硬币', f'Homestead income: {income:,} coins',
                     f'農園の収入：{income:,} コイン')] if income else []
    part = f'{income / planned:.0%}'
    return [text(lang, f'家园收入：{income:,} 硬币，循环模式试算 {planned:,}（{part}，统计 {hours:.0f} 小时）',
                 f'Homestead income: {income:,} coins, the loop mode plans {planned:,} ({part} in {hours:.0f} h)',
                 f'農園の収入：{income:,} コイン。ループモードの試算は {planned:,}（{part}、集計 {hours:.0f} 時間）')]


def _stations(data, day, lang):
    """
    The stations of the homestead that stood still longest that day
    """
    stations = ((data.get('days') or {}).get(day) or {}).get('stations') or {}
    rows = []
    for station in stations.values():
        hours = station.get('stopped_h') or 0
        if hours < 1:
            continue
        name = station.get('name') or ''
        if isinstance(name, dict):
            name = name.get(lang) or name.get('zh-CN') or ''
        name = game_name(name, lang)
        causes = station.get('causes') or {}
        cause = max(causes, key=causes.get) if causes else ''
        if cause == 'not_used':
            # no task opens it on any day: nothing to tell every day
            continue
        why = text(lang, *STATION_TEXT.get(cause, (cause, cause)))
        lacks = station.get('lacks') or {}
        if cause == 'material' and lacks:
            why += text(lang, '（', ' (', '（') + _item(max(lacks, key=lacks.get), lang) + text(lang, '）', ')', '）')
        rows.append((hours, name, why))
    rows.sort(reverse=True)
    return [text(lang, f'{name}停工 {hours:.1f} 小时：{cause}', f'{name} stood still for {hours:.1f} h: {cause}',
                 f'{name}が{hours:.1f}時間止まりました：{cause}')
            for hours, name, cause in rows[:STATIONS] if name]


def report(config, row, lang='zh-CN', current=True, folder=None, now=None):
    """
    Args:
        config (Config):
        row (dict): A day of DayHistory
        lang (str): Of module.config.texts.LANGS
        current (bool): If the day is still running

    Returns:
        tuple[str, list[str]]: Title and lines
    """
    date = datetime.strptime(row['day'], '%Y-%m-%d').strftime('%m-%d')
    daily, weekly = _level(row, 'daily'), _level(row, 'weekly')
    title = text(lang, f'APC 日报 {date}', f'APC report {date}', f'APC 日次レポート {date}')
    if daily:
        title = text(lang, f'{title}：日常 {daily}', f'{title}: daily {daily}', f'{title}：デイリー {daily}')

    lines = []
    parts = []
    if daily:
        parts.append(text(lang, f'日常活跃 {daily}', f'Daily activity {daily}', f'デイリー活躍度 {daily}'))
    if weekly:
        parts.append(text(lang, f'周常活跃 {weekly}', f'Weekly activity {weekly}', f'ウィークリー活躍度 {weekly}'))
    if _level(row, 'battle_pass'):
        level = row['level']['battle_pass'][0]
        parts.append(text(lang, f'游记 {level} 级', f'Battle pass level {level}', f'漫遊記 レベル{level}'))
    if current and row['level'].get('stamina'):
        stamina = row['level']['stamina'][0]
        parts.append(text(lang, f'体力剩 {stamina}', f'{stamina} stamina left', f'スタミナ残り {stamina}'))
    if parts:
        lines.append(' · '.join(parts))

    done = [text(lang, *GAIN_TEXT[name]).format(f'{row["gain"][name]:,}')
            for name in GAIN_TEXT if row['gain'].get(name)]
    if done:
        lines.append(text(lang, '完成：', 'Done: ', '完了：') + text(lang, '、', ', ', '、').join(done))
    lines += _released(_side_file(config, 'kibo_box', folder), row, lang)
    lines += _swapped(_side_file(config, 'grow', folder), row['day'], lang)
    lines += _vein_waits(_side_file(config, 'kibo_grow', folder), row['day'], lang)
    lines += _handed_in(_side_file(config, 'events', folder).get('events') or {}, row['day'], lang)
    owned = []
    for name, names in AMOUNT_TEXT.items():
        first, last = row['amount'].get(name, (0, 0))
        told = (row.get('least') or {}).get(name) or (None, None)
        least = [is_bound(name, value, noted) for value, noted in zip((first, last), told)]
        if last and any(least):
            # The difference of two lower bounds tells nothing
            owned.append(text(lang, *names) + (
                text(lang, f' 至少 {last:,}', f' at least {last:,}', f' {last:,} 以上') if least[1] else
                text(lang, f' 现有 {last:,}', f' {last:,} now', f' 現在 {last:,}')))
        elif last:
            owned.append(f'{text(lang, *names)} {last - first:+,}{text(lang, "（现有 ", " (now ", "（現在 ")}{last:,}'
                         f'{text(lang, "）", ")", "）")}')
    if owned:
        lines.append(text(lang, '收支：', 'Balance: ', '収支：') + text(lang, '、', ', ', '、').join(owned))
    lines += _sale_week(row, lang)
    lines += _home_income((_side_file(config, 'home_loop', folder).get('days') or {}).get(row['day']) or {}, lang)

    left = undone(config, row, lang, current=current, folder=folder, now=now)
    if left:
        lines.append(text(lang, '没做完：', 'Not done:', '終わらなかったこと：'))
        lines += [f'- {line}' for line in left]
    else:
        lines.append(text(lang, '没有落下的。', 'Nothing was left undone.', 'やり残しはありません。'))

    runs = sum(entry['runs'] for entry in row['tasks'].values())
    minutes = sum(entry['seconds'] for entry in row['tasks'].values()) // 60
    lines.append(text(lang, f'共运行 {runs} 次任务，{minutes // 60} 小时 {minutes % 60} 分钟',
                      f'{runs} task runs, {minutes // 60} h {minutes % 60} min',
                      f'タスクを{runs}回実行、{minutes // 60}時間{minutes % 60}分'))
    return title, lines


def report_of(config, when=None, lang='zh-CN', folder=None, now=None):
    """
    Args:
        config (Config):
        when (datetime): The time the report was due, default now: a report APC was not running for is about the day
            it was due in. The first MORNING hours of a game day belong to the day before
        lang (str): Of module.config.texts.LANGS

    Returns:
        tuple[str, list[str]]: Title and lines
    """
    now = now or getnow()
    when = when or now
    day = server_day(when)
    if when - day_start(day) < timedelta(hours=MORNING):
        day = server_day(day_start(day) - timedelta(hours=1))
    history = DayHistory(config, folder=folder)
    # Closes a row of an earlier day
    today = history.today(now)
    if day != today['day']:
        for row in history.days():
            if row['day'] == day:
                return report(config, row, lang, current=False, folder=folder, now=now)
    return report(config, today, lang, folder=folder, now=now)
