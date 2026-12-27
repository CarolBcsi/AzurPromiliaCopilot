"""
The progress 日渡尘影 keeps of a stage: the room reached, the time its earlier rooms took and the teams. A lost room is
fought again with what is left of the clock, and the question of the stage in progress (继续挑战 / 放弃挑战) stands in
front of every other stage until that room is won or the progress is given up.

A room that needs more time than the save has left is never won, and 日渡尘影 stands still for ever (恒溯圜影Ⅶ, live
12-19 to 12-25: five losses in room 2, each on the clock after the same 5 minutes, with a third of the last bar of the
boss left). RoomMeter measures how a fight ends, AbyssSave counts it and says when the save is stuck.
"""
from collections import deque
from dataclasses import dataclass

from module.ocr.ocr import Ocr
from tasks.combat.boss_catch import boss_bar
from tasks.combat.controller import OCR_TIMER, parse_clock

# The save is stuck after this many losses in a row on the clock with more than SAVE_MISSING % more damage needed ...
SAVE_CLOCK_LOSSES = 3
SAVE_MISSING = 10
# ... or after this many losses in a row of any kind: the team fell, it was close, or no bar of a boss was read
SAVE_LOSSES = 5
# The last two reads of the clock are not above this when the time ran out (cut-ins hide it for a few seconds)
CLOCK_END = 15
# Seconds between two reads of the clock: OCR takes 60-100 ms of a fight by hand
CLOCK_READ_MIN = 2
CLOCK_READ_MAX = 30
# Seconds between two reads of the bar, and how old the last ones may be at the end to say what was left
BAR_READ = 0.5
BAR_OLD = 30


class RoomMeter:
    """
    What the HUD tells about a room while it is fought: the clock (剩余 05:14) and the bars of its boss
    """

    def __init__(self, hp_bars=()):
        """
        Args:
            hp_bars (tuple[int, ...]): AbyssRoom.hp_bars, () for a boss with one bar or if not known
        """
        self.hp_bars = hp_bars
        self.lives = 1
        self._clocks = deque(maxlen=2)
        self._bars = deque(maxlen=5)
        self._clock_next = 0.
        self._bar_next = 0.
        self._now = 0.

    def look(self, image, now):
        """
        Args:
            image (np.ndarray): 1280x720 RGB screenshot with the HUD of the stage
            now (float): time.time()
        """
        self._now = now
        if now >= self._bar_next:
            self._bar_next = now + BAR_READ
            self.add_bar(boss_bar(image), now)
        if now >= self._clock_next:
            seconds = parse_clock(Ocr(OCR_TIMER, name='AbyssClock').ocr_single_line(image))
            self.add_clock(seconds)
            # Seldom while much is left, close to the end every two seconds
            wait = CLOCK_READ_MIN * 2 if seconds is None else (seconds - CLOCK_END) / 2
            self._clock_next = now + min(max(wait, CLOCK_READ_MIN), CLOCK_READ_MAX)

    def add_clock(self, seconds):
        if seconds is not None:
            self._clocks.append(seconds)

    def add_bar(self, bar, now):
        """
        Args:
            bar (BossBar | None):
            now (float):
        """
        self._now = now
        if bar is None or bar.ratio is None or not bar.lives:
            return
        self.lives = max(self.lives, bar.lives)
        self._bars.append((now, bar.lives, bar.ratio))

    @property
    def on_clock(self):
        """
        Returns:
            bool: If the fight ended because the time ran out. Two reads say so, one may be misread
        """
        return len(self._clocks) == 2 and max(self._clocks) <= CLOCK_END

    @property
    def missing(self):
        """
        Returns:
            int | None: How much more damage the fight needed at least, in % of the damage it did: 28 with 22 % of the
                boss left. None if its bar was not read at the end
        """
        shares = self.hp_bars if len(self.hp_bars) >= self.lives else (1,) * self.lives
        left = sorted((shares[-lives] * ratio + sum(shares[len(shares) - lives + 1:])) / sum(shares)
                      for at, lives, ratio in self._bars if self._now - at <= BAR_OLD)
        if not left:
            return None
        left = left[len(left) // 2]
        return min(round(100 * left / (1 - left)), 999) if left < 1 else 999


@dataclass
class AbyssSave:
    """
    Abyss.SaveRecord, "stage:room:lost:clock:missing:level:day:state": the save the game keeps, there is one at most.
    Without a loss (`lost` 0) once a stage started anew
    """
    # AbyssStage id and its room, from 0
    stage: int
    room: int
    # Losses in a row in that room out of the same save, and how many of the last ones the clock ended
    lost: int = 0
    clock: int = 0
    # RoomMeter.missing of the last loss, -1 if not known
    missing: int = -1
    # Weakest level of the team (GrowTeamLevel) and game day of the last loss
    level: int = 0
    day: str = ''
    # 'told': the player knows that it is stuck; 'giving': 放弃挑战 was clicked; 'failed': that did not work
    state: str = ''

    @classmethod
    def load(cls, text):
        """
        Args:
            text (str): Abyss.SaveRecord

        Returns:
            AbyssSave | None:
        """
        items = text.split(':')
        try:
            stage, room, lost, clock, missing, level = map(int, items[:6])
            day, state = items[6:]
        except ValueError:
            return None
        return cls(stage, room, lost, clock, missing, level, day, state)

    def dump(self):
        return ':'.join(map(str, (self.stage, self.room, self.lost, self.clock, self.missing, self.level, self.day,
                                  self.state)))

    def is_of(self, stage, room):
        """
        Args:
            stage (int): AbyssStage id
            room (int | None): From 0, None if not readable: no record is of it then

        Returns:
            bool: If this is the record of the save of that room
        """
        return (self.stage, self.room) == (stage, room)

    @property
    def stuck(self):
        """
        Returns:
            bool: If the room can not be won out of this save by the team that lost it
        """
        return self.lost >= SAVE_LOSSES or self.clock >= SAVE_CLOCK_LOSSES and self.missing > SAVE_MISSING


def stuck_message(lang, name, save, give_up):
    """
    Args:
        lang (str): notify_lang()
        name (str): Name of the stage
        save (AbyssSave):
        give_up (bool): If APC gives it up by itself (Abyss.GiveUpSave)

    Returns:
        tuple[str, list[str]]: Title and lines: what is stuck, why, and what helps
    """
    room, clock, missing = save.room + 1, save.clock, save.missing
    if lang == 'ja-JP':
        why = f'第{room}室で{save.lost}回連続で敗北しました'
        if clock:
            why += '。毎回時間切れです' if clock >= save.lost else f'。最近の{clock}回は時間切れです'
        if missing > 0:
            why += f'。前回は少なくともあと{missing}%のダメージが必要でした'
        lines = [why, 'ゲームがこのステージの進行状況を保存しているため、残り時間でこの部屋に挑む'
                      'ことしかできません。'
                      '突破するか放棄するまで、天道の余塵のほかのステージには挑戦できません']
        if give_up:
            lines.append('「突破できない進行状況を自動で放棄」がオンです。'
                         'APC が「挑戦放棄」を選び、第1室からやり直します')
        else:
            lines += [
                '次のどれかで解決できます：',
                '1. チームを強化する。レベルが上がるとすぐ再挑戦し、それまでは2日ごとに試します',
                '2. ゲームで天道の余塵に入り、確認画面で「挑戦放棄」を選ぶ。第1室からやり直しになります',
                '3. 天道の余塵の設定で「突破できない進行状況を自動で放棄」をオンにする']
        return f'天道の余塵：{name}で止まっています', lines
    en = lang == 'en-US'
    if en:
        why = f'Room {room} was lost {save.lost} times in a row'
        if clock:
            why += ', the time ran out each time' if clock >= save.lost else f', the last {clock} on the clock'
        if missing > 0:
            why += f'. The last try needed at least {missing}% more damage'
    else:
        why = f'第 {room} 间连续输了 {save.lost} 次'
        if clock:
            why += '，每次都是时间用完' if clock >= save.lost else f'，最近 {clock} 次是时间用完'
        if missing > 0:
            why += f'，最近一次至少还差 {missing}% 的伤害'
    lines = [why]
    if en:
        lines.append('The game keeps the progress of this stage: only this room can be fought, with the time that is '
                     'left. No other stage of 日渡尘影 opens until it is won or given up')
        if give_up:
            lines.append('Give Up a Stuck Stage is on: APC chooses 放弃挑战, the stage starts again at room 1')
        else:
            lines += [
                'What helps, one of these:',
                '1. Grow the team. The room is tried again once its level rose, otherwise every two days',
                '2. Enter 日渡尘影 in the game and choose 放弃挑战 in its question. The stage starts again at room 1',
                '3. Turn on "Give Up a Stuck Stage" in the settings of 日渡尘影']
        return f'日渡尘影 is stuck at {name}', lines
    lines.append('游戏存着这一关的进度，每次只能用剩下的时间打这一间。打过去或放弃之前，日渡尘影的其他关卡都打不了')
    if give_up:
        lines.append('已打开「自动放弃打不过的进度」，APC 会点「放弃挑战」，这一关从第 1 间重新开始')
    else:
        lines += [
            '下面的办法任选一个：',
            '1. 提升队伍。队伍等级提升后会马上再试这一间，否则每两天试一次',
            '2. 在游戏里进入日渡尘影，在弹窗里点「放弃挑战」，这一关从第 1 间重新开始',
            '3. 在日渡尘影的设置里打开「自动放弃打不过的进度」']
    return f'日渡尘影卡在{name}', lines


def dropped_message(lang, name, save, days):
    """
    Args:
        lang (str):
        name (str):
        save (AbyssSave): Given up
        days (int): Days its stage waits while the team stays as it is

    Returns:
        tuple[str, list[str]]: Title and lines
    """
    if lang == 'en-US':
        return f'Gave up the progress of {name}', [
            f'Room {save.room + 1} was lost {save.lost} times in a row. 日渡尘影 goes on with the other stages',
            f'This one starts again at room 1 once the team grew, or in {days} days']
    if lang == 'ja-JP':
        return f'{name}の進行状況を放棄しました', [
            f'第{save.room + 1}室で{save.lost}回連続で敗北しました。天道の余塵はほかのステージを続けます',
            f'このステージは、チームのレベルが上がるか{days}日たつと、第1室からやり直します']
    return f'已放弃{name}的进度', [
        f'第 {save.room + 1} 间连续输了 {save.lost} 次。日渡尘影接着打其他关卡',
        f'这一关等队伍等级提升，或 {days} 天后从第 1 间重新打']


def not_dropped_message(lang, name):
    """
    Returns:
        tuple[str, list[str]]: Title and lines
    """
    if lang == 'en-US':
        return f'{name}: please give it up by hand', [
            '放弃挑战 did not work, 日渡尘影 stops for today. Please enter 日渡尘影 in the game and choose 放弃挑战 '
            'in its question']
    if lang == 'ja-JP':
        return f'{name}：手動で「挑戦放棄」を選んでください', [
            '「挑戦放棄」が自動ではうまくいかず、天道の余塵は今日はここまでにします。'
            'ゲームで天道の余塵に入り、確認画面で「挑戦放棄」を選んでください']
    return f'{name}：请手动放弃挑战', [
        '自动点「放弃挑战」没有成功，日渡尘影今天先停下。请在游戏里进入日渡尘影，在弹窗里点「放弃挑战」']
