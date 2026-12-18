"""
Chinese step names for the 当前运行 card of the GUI (issue #52).

Every ``logger.hr(title, level)`` of level 1-3 is followed by one line ``[Step<level>] <中文步骤名>``.
The overview card of the GUI shows the latest step of each level as a breadcrumb under the running task
(家园：一键收取 > 收取 家园收获篮 > 前往 家园), and the 步骤 filter of the log panel shows these lines only.
The English rule above stays as it is for the logs.

A title is looked up in STEPS: the key is the title as the code writes it, ``{}`` where an f-string puts a value; the
value is the Chinese text, its ``{}`` take the values in the same order (a value in VALUES is translated, such as a page
or a basket; fewer ``{}`` drop the rest). A title that is not in STEPS is shown as it is.
"""
import re

from alasio.logger import logger

STEPS = {
    # login and device
    'App start': '启动游戏',
    'App stop': '关闭游戏',
    'App restart': '重启游戏',
    'App login': '登录游戏',
    'CloudWeb app start': '启动云游戏',
    'Bilibili Cloud start': '启动 B 站云游戏',
    'Cloud login': '云游戏登录',
    'MaaTouch init': '初始化触控',
    # pages
    'UI ensure': '确认当前界面',
    'UI ensure index': '确认当前界面',
    'UI goto {}': '前往 {}',
    'UI input number': '输入数量',
    # freebies and daily
    'Sign-in': '签到',
    'Mail': '领取邮件',
    'Achievement': '领取成就奖励',
    'Event rewards': '领取活动奖励',
    'Journey record': '领取旅程记录奖励',
    'Kibo codex': '领取奇波图鉴奖励',
    'Kibo survey': '奇波调查',
    'Pami post': '查看帕米邮局',
    'Shop free packs': '商店：领取免费礼包',
    'Activity {}': '活跃度：{}',
    'Activity sweep {}': '活跃度：扫荡 {}',
    'Battle pass tasks': '游记：领取任务经验',
    'Battle pass rewards': '游记：领取奖励',
    'Battle pass progress {}': '游记：进度 {}',
    'Battle pass 灵子': '游记：选择灵子',
    'Battle pass 灵子 box in the bag': '游记：打开背包里的灵子箱',
    'Redeem {}': '兑换码 {}',
    'Redeem enter': '兑换码：打开',
    'Redeem input': '兑换码：输入',
    'Redeem submit': '兑换码：提交',
    # combat
    'Combat': '战斗',
    'Combat prepare': '战斗：准备',
    'Combat execute': '战斗：自动战斗中',
    'Combat finish': '战斗：结算',
    'Combat leave': '战斗：离开',
    'Combat defeat exit': '战斗：战败退出',
    'Combat leftover': '战斗：处理上次没打完的战斗',
    'Combat squad': '换上战斗编队',
    'Combat squad, back': '换回原来的编队',
    'Field fight': '野外战斗',
    'World fight at {}': '大世界战斗：{}',
    'Stamina potion': '使用体力药',
    'Team active set': '切换出战队伍',
    'Dungeon stage set': '日常委托：选择关卡',
    'Dungeon double drop {}': '日常委托：双倍掉落 {}',
    'Dungeon weekly {}': '日常委托：周常次数 {}',
    'Main quest {}': '主线关卡 {}',
    'Main quest {} {}': '主线关卡 {} {}',
    'Crisis tier set': '危机讨伐：选择难度',
    'Crisis stage set': '危机讨伐：选择关卡',
    'Abyss mode {}': '日渡尘影：{}',
    'Abyss stage {}{}': '日渡尘影：{}{}',
    'Abyss team {} from preset {}': '日渡尘影：第 {} 队用预设 {}',
    'Abyss fight': '日渡尘影：战斗',
    'Abyss rewards': '日渡尘影：领取星级奖励',
    'Abyss defeat exit': '日渡尘影：战败退出',
    'Abyss leftover': '日渡尘影：处理上次没打完的关卡',
    'Abyss resumed stage': '日渡尘影：继续上次的关卡',
    '{} Lv.{} ({} team)': '日渡尘影：{} Lv.{}（{} 队）',
    '{} Lv.{} ({} teams)': '日渡尘影：{} Lv.{}（{} 队）',
    'Trial {}': '群星的试炼：{}',
    'Trial enter': '群星的试炼：进入',
    'Trial leave': '群星的试炼：离开',
    'Trial leftover': '群星的试炼：处理上次没打完的',
    'Track {}': '追踪任务：{}',
    # kibo duel
    'Duel lessons': '奇波对决：教学',
    'Duel challenge {} {} Lv.{}': '奇波对决：挑战 {} {} Lv.{}',
    'Duel leftover': '奇波对决：处理上次没下完的对局',
    'Duel talk': '奇波对决：对话',
    'Duel team': '奇波对决：编队',
    'Duel start': '奇波对决：开始',
    'Duel play': '奇波对决：对局中',
    'Duel forfeit': '奇波对决：认输',
    'Duel region claim': '奇波对决：领取地区奖励',
    # homestead
    'Home collect': '家园：一键收取',
    'Collect {}': '收取 {}',
    'Home farm': '家园：农田',
    'Farm collect': '农田：收获',
    'Farm plant': '农田：播种',
    'Home feed': '家园：投喂',
    'Home cook': '家园：烹饪锅',
    'Home mill': '家园：磨坊',
    'Home hatch': '家园：孵化桩',
    'Hatch collect': '孵化桩：收取奇波',
    'Hatch incubate': '孵化桩：放入奇波蛋',
    'Home labour': '家园：劳作派驻',
    'Home ranch': '家园：牧场',
    'Home forge': '家园：锻造铺',
    'Home order': '家园：订单',
    'Home produce': '家园：生产订单材料',
    'Produce {}': '生产：{}',
    'Building collect': '建筑管理：收取',
    'Home tech': '家园：心得',
    'Construct': '家园：放置建筑',
    'Build homestead': '家园：建造',
    'Scene enter': '进入家园场景',
    'Scene leave': '离开家园场景',
    'Expand: permit': '家园扩建：购买许可',
    'Expand: hand in': '家园扩建：上交许可',
    'Seed shop': '栗栗花小铺：买种子',
    'Seed shop open': '打开栗栗花小铺',
    'Totem buy': '图腾柱：购买',
    'Totem search': '图腾柱：查找',
    'Totem upgrade {} Lv{}': '图腾柱：升级 {} 到 Lv{}',
    # shops and bag
    'Shop {}': '商店：{}',
    'Shop 闪亮奇珍': '商店：闪亮奇珍',
    'Shop scan {}': '商店：查看货架',
    'Buy {}({}) x{}': '购买 {}（{}）×{}',
    'Special exchange': '特殊兑换',
    'Special exchange: to the village chief': '特殊兑换：前往村长处',
    'World shops': '野外商店',
    'World shop: {}': '野外商店：{}',
    'World shop: to {}': '野外商店：前往 {}',
    'Bag boxes': '背包：打开自选箱',
    'Bag plan': '背包：规划',
    'Next team': '背包：下一支队伍',
    'Open {}': '打开 {}',
    '星赐合成 {} x{}': '星赐合成 {} ×{}',
    # growth
    'Growth plan': '养成规划',
    'Grow spent': '养成消耗',
    'Team level': '养成队伍：等级',
    'Team kibo': '养成队伍：奇波',
    'Team gear': '养成队伍：装备',
    'Team 灵子': '养成队伍：灵子',
    'Team 星赐': '养成队伍：星赐',
    'Daily character level-up': '每日养成：角色升级',
    'Daily kibo level-up': '每日养成：奇波升级',
    'Daily 灵子 level-up': '每日养成：灵子升级',
    'Gear enhance: character {}, slot {}': '装备强化：{}，第 {} 件',
    '星赐 one-key: character {}': '星赐一键装配：{}',
    'Kibo planner': '奇波规划',
    '{}: {} Lv{} -> {}': '奇波养成 {}：{} Lv{} → {}',
    'Evolve {} -> {}': '奇波进阶：{} → {}',
    'Team setup': '编队设置',
    'Two teams': '编队设置：两支队伍',
    # world
    'Route run': '按路线跑图',
    'Leg {}, {} targets': '路段：{}，{} 个目标',
    'World goto {} ({}, {})': '前往 {}（{}，{}）',
    'World leave indoors': '离开室内',
    'Goto': '走向目标',
    'Goto Fly': '飞向目标',
    'Teleport {}': '传送到 {}',
    'Teleport track {}': '大地图：追踪 {}',
    'Teleport untrack {}': '大地图：取消追踪 {}',
    'Teleport check {}': '检查传送点 {}',
    'Bigmap scan {}': '大地图：扫描 {}',
    'Mount snack bag replenish': '补充坐骑零食袋',
    'Explore {}': '探索：{}',
    'Explore Challenges T{} (score {})': '探索挑战 T{}（得分 {}）',
    'Minigame T{} pl={} (3★={})': '小游戏 T{}（地图 {}，三星 {}）',
    'Unlock energy door {} for {}': '解锁能量门 {}（{}）',
    'Kibo catch': '捕捉奇波',
    'Kibo spot {}': '奇波点位：{}',
    'Kibo farm: {} ({}, family={}, target={})': '刷奇波：{}（{}，家族 {}，目标 {}）',
    'Kibo codex read': '读取奇波图鉴',
    'Particle read': '读取元素微粒',
    'Particle camp {} at {}': '元素微粒营地：{}（{}）',
    'Stroll {}': '逛街：{}',
    'Stroll {} leg {}/{}': '逛街：{} 第 {}/{} 段',
    'Stroll report {}': '逛街：{} 结果',
    # story
    'Story run': '主线剧情',
    'Story target': '剧情：找目标',
    'Story step {}': '剧情步骤：{}',
    'Story act {}': '剧情动作：{}',
    'Story enter {}': '剧情：进入 {}',
    'Story walk to the marker': '剧情：走向标记',
    'Story cook {} x{}': '剧情：烹饪 {} ×{}',
    'Quest journal': '查看任务日志',
    'Game time set {}:00': '调整游戏时间到 {}:00',
    # tools
    'Device check': '设备检查',
    'Device': '设备检查：设备',
    'Display': '设备检查：显示',
    'Game': '设备检查：游戏',
    'Screenshot': '设备检查：截图',
    'Page': '设备检查：界面',
    'Result': '设备检查：结果',
    'Game settings calibration': '游戏设置一键校准',
    'Calibrate game settings': '校准游戏设置',
    '一键方案配置 / Onboarding Preset': '一键方案配置',
    '变更摘要 / Summary': '一键方案配置：变更摘要',
    '可选开启 / Opt-in': '一键方案配置：可选开启',
    '安全边界 / Safety': '一键方案配置：安全边界',
}

# Values that the code puts into a title and that have a Chinese name
VALUES = {
    'daily': '日常',
    'weekly': '周常',
    'HOME_COLLECT': '家园收获篮',
    'HOME_COLLECT_RANCH': '牧场收获篮',
    'page_main': '大世界',
    'page_menu': '菜单',
    'page_activity': '活跃度',
    'page_battle_pass': '游记',
    'page_mail': '邮件',
    'page_event': '活动',
    'page_commission': '委托',
    'page_commission_star': '星级委托',
    'page_dungeon_daily': '日常委托',
    'page_weekly_remnant': '往厄残影',
    'page_crisis': '危机讨伐',
    'page_main_quest': '主线关卡',
    'page_abyss': '日渡尘影',
    'page_abyss_stages': '日渡尘影关卡',
    'page_abyss_prepare': '日渡尘影出战准备',
    'page_abyss_rewards': '日渡尘影星级奖励',
    'page_combat_result': '战斗结算',
    'page_main_quest_result': '主线关卡结算',
    'page_combat_chest': '战斗宝箱',
    'page_training': '入门训练',
    'page_bag': '背包',
    'page_journey': '旅程记录',
    'page_shop': '商店',
    'page_codex': '图鉴',
    'page_achievement': '成就',
    'page_home': '家园',
    'page_home_order': '家园订单',
    'page_home_food': '奇波餐桌',
    'page_home_farm': '农田',
    'page_home_seed': '种子',
    'page_home_building': '建筑管理',
    'page_home_cook': '烹饪锅',
    'page_home_hatch': '孵化桩',
    'page_home_produce': '生产建筑',
    'page_home_forge': '锻造铺',
    'page_home_rare_shop': '闪亮奇珍',
    'page_home_labour': '劳作管理',
    'page_home_ranch': '牧场',
    'page_home_ranch_manage': '牧场管理',
    'page_home_tech': '家园心得',
    'page_home_tech_tree': '心得树',
    'page_bigmap': '大地图',
    'page_bigmap_detail': '大地图详情',
    'page_bigmap_mark': '大地图标记',
    'page_worldmap': '世界地图',
    'page_starlink': '星结卡',
    'page_get_pet': '获得奇波',
    'page_duel_prep': '奇波对决准备',
    'page_duel_editor': '奇波对决编队',
    'page_duel_result': '奇波对决结算',
    'page_duel_victory': '奇波对决胜利',
    'page_duel_center': '奇波对决中心',
    'page_duel_map': '奇波对决地图',
    'page_settings': '设置',
    'page_codex_shop': '图鉴商店',
    'page_hatch_cards': '星结卡选择',
    'page_character': '角色',
    'page_level': '角色升级',
    'page_soul_replace': '灵子替换',
    'page_soul_picker': '灵子选择',
    'page_soul': '灵子',
    'page_gear_enhance': '装备强化',
    'page_star_confirm': '星赐确认',
    'page_star_result': '星赐结果',
    'page_kibo': '奇波',
    'page_feed_refund': '喂食返还',
    'page_feed': '奇波喂食',
    'page_team': '编队',
    'page_quest': '任务',
    'page_time': '游戏时间',
    'page_oculus': '星律',
    'page_world_shop': '野外商店',
}


def _compile(template):
    return re.compile('(.+?)'.join(re.escape(part) for part in template.split('{}')), re.S)


# Titles without a value are looked up directly; the others are matched by their literal parts, the most literal first
_PATTERNS = sorted(
    ((_compile(key), value) for key, value in STEPS.items() if '{}' in key),
    key=lambda item: -len(item[0].pattern),
)


def step_text(title):
    """
    Args:
        title (str): Title of logger.hr()

    Returns:
        str: Its Chinese step name, or the title itself
    """
    title = str(title)
    if title in STEPS:
        return STEPS[title]
    for pattern, text in _PATTERNS:
        match = pattern.fullmatch(title)
        if match:
            return text.format(*(VALUES.get(value, value) for value in match.groups()))
    return title


def install():
    """
    Follow every logger.hr() of level 1-3 with its step line. Called once by the scheduler of the worker.
    """
    if getattr(logger.hr, 'apc_step', False):
        return
    hr = logger.hr

    def hr_step(title, level=3, **kwargs):
        hr(title, level=level, **kwargs)
        if 1 <= level <= 3:
            logger.info(f'[Step{level}] {step_text(title)}')

    hr_step.apc_step = True
    logger.hr = hr_step
