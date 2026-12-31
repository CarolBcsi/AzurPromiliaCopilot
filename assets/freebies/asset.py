from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/freebies'

# Title 成就 of the achievements page
ACHIEVEMENT_CHECK = Asset(
    path=_path_, name='ACHIEVEMENT_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 121, 52), color=(129, 141, 130)
            # source='~a02_achievement.webp'
        ),
        Template(
            lang='jp', area=(71, 22, 126, 55), color=(115, 129, 117)
            # source='~page_achievement.webp'
        ),
    )
)
# Title 成就奖励 of the list of the point milestones, opened by the chest
ACHIEVEMENT_REWARD_CHECK = Asset(
    path=_path_, name='ACHIEVEMENT_REWARD_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(352, 101, 433, 123), color=(143, 142, 134)
            # source='~a03_chest_tap.webp'
        ),
        Template(
            lang='jp', area=(347, 96, 438, 126), color=(136, 135, 127)
            # source='~jp_ach_reward.webp'
        ),
    )
)
# Kibo codex 星临图志: the title at the top left
CODEX_CHECK = Asset(
    path=_path_, name='CODEX_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 164, 52), color=(182, 181, 186)
            # source='~tuzhi.webp'
        ),
        Template(
            lang='jp', area=(71, 23, 167, 54), color=(196, 195, 197)
            # source='~page_codex.webp'
        ),
    )
)
# Kibo codex: the screen LEVEL UP!! after claiming survey levels, closed by 点击继续
CODEX_LEVEL_UP = Asset(
    path=_path_, name='CODEX_LEVEL_UP',
    button=(560, 640, 720, 680),
    template=lambda: (
        Template(
            area=(594, 95, 690, 114), color=(105, 138, 146)
            # source='~tuzhi_levelup.webp'
        ),
        Template(
            lang='jp', area=(588, 95, 694, 114), color=(106, 139, 146)
            # source='~jp_codex_levelup.webp'
        ),
    )
)
# Kibo codex: the button 调查奖励 at the bottom right, shown only when survey levels can be claimed
CODEX_REWARD = Asset(
    path=_path_, name='CODEX_REWARD',
    button=(1195, 600, 1275, 680),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1198, 658, 1266, 677), color=(151, 143, 126)
            # source='~tuzhi.webp'
        ),
        Template(
            lang='jp', area=(1188, 653, 1272, 681), color=(132, 125, 112)
            # source='~kiboskill_2_codex_cards.webp'
        ),
    )
)
# Events page: the header 活动 at the top left
EVENT_CHECK = Asset(
    path=_path_, name='EVENT_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(40, 22, 120, 52), color=(203, 205, 208)
            # source='~menu_events.webp'
        ),
        Template(
            lang='jp', area=(33, 18, 167, 59), color=(231, 232, 231)
            # source='~page_event.webp'
        ),
    )
)
# Events page: the banner 来自星海的礼赠 at the bottom left, opens the sign-in page
EVENT_GOTO_SIGNIN = Asset(
    path=_path_, name='EVENT_GOTO_SIGNIN',
    button=(150, 640, 300, 680),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(157, 650, 277, 670), color=(134, 174, 175)
            # source='~menu_events.webp'
        ),
    )
)
# The white mark in the red dot of the opened tab, on banners of any colour
EVENT_TAB_DOT = Asset(
    path=_path_, name='EVENT_TAB_DOT',
    search=(278, 90, 301, 640),
    match=Template.match_template_luma,
    similarity=0.82,
    template=lambda: (
        Template(
            area=(284, 480, 295, 491), color=(227, 129, 129)
            # source='~event_delivery_dot.webp'
        ),
    )
)
# 获得！ over a single item shown alone, e.g. an egg of the kibo survey, closed by a tap anywhere
GET_SHOWCASE = Asset(
    path=_path_, name='GET_SHOWCASE',
    button=(440, 600, 840, 690),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(604, 130, 681, 160), color=(210, 232, 232)
            # source='~s04_reward6.webp'
        ),
        Template(
            lang='jp', area=(602, 176, 674, 224), color=(172, 177, 170)
            # source='~jp_ac_0bb82934.webp'
        ),
    )
)
# Journey record 星之旅录: the title at the top left
JOURNEY_CHECK = Asset(
    path=_path_, name='JOURNEY_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 26, 164, 53), color=(200, 195, 187)
            # source='~lvlu_tab1.webp'
        ),
        Template(
            lang='jp', area=(33, 14, 192, 61), color=(198, 191, 181)
            # source='~page_journey.webp'
        ),
    )
)
# Mailbox: the title 邮箱
MAIL_CHECK = Asset(
    path=_path_, name='MAIL_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(861, 82, 904, 104), color=(135, 137, 137)
            # source='~menu_mail.webp'
        ),
        Template(
            lang='jp', area=(809, 77, 957, 105), color=(71, 76, 76)
            # source='~page_mail.webp'
        ),
    )
)
# Mailbox: the button 全部领取 (claim all attachments). It looks the same whether or not anything is left
MAIL_CLAIM_ALL = Asset(
    path=_path_, name='MAIL_CLAIM_ALL',
    button=(365, 584, 530, 612),
    template=lambda: (
        Template(
            area=(417, 590, 477, 606), color=(116, 117, 118)
            # source='~menu_mail.webp'
        ),
        Template(
            lang='jp', area=(414, 586, 480, 610), color=(87, 89, 91)
            # source='~page_mail.webp'
        ),
    )
)
# Main menu: the label 成就 of the achievements entry
MENU_GOTO_ACHIEVEMENT = Asset(
    path=_path_, name='MENU_GOTO_ACHIEVEMENT',
    button=(1175, 632, 1225, 690),
    match=Template.match_template_luma_glyph,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(1184, 666, 1218, 683), color=(186, 196, 204)
            # source='~a01_menu.webp'
        ),
        Template(
            lang='jp', area=(1163, 659, 1235, 689), color=(141, 156, 169)
            # source='~042_menu2.webp'
        ),
    )
)
# Main menu: the label 星临图志 of the kibo codex entry
MENU_GOTO_CODEX = Asset(
    path=_path_, name='MENU_GOTO_CODEX',
    button=(870, 630, 950, 690),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(878, 667, 942, 683), color=(156, 159, 159)
            # source='~s02.webp'
        ),
        Template(
            lang='jp', area=(855, 661, 961, 688), color=(99, 104, 108)
            # source='~042_menu2.webp'
        ),
    )
)
# Main menu: the label 活动 of the events entry
MENU_GOTO_EVENT = Asset(
    path=_path_, name='MENU_GOTO_EVENT',
    button=(887, 18, 931, 76),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(893, 59, 923, 75), color=(74, 77, 77)
            # source='~hud_tl_spiral_open.webp'
        ),
        Template(
            lang='jp', area=(880, 58, 940, 77), color=(37, 41, 40)
            # source='~jp_menu_labels.webp'
        ),
    )
)
# Main menu: the label 旅录 of the journey record entry
MENU_GOTO_JOURNEY = Asset(
    path=_path_, name='MENU_GOTO_JOURNEY',
    button=(835, 22, 875, 77),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(838, 58, 874, 76), color=(67, 72, 67)
            # source='~s02.webp'
        ),
        Template(
            lang='jp', area=(838, 58, 876, 77), color=(65, 68, 65)
            # source='~jp_menu_labels.webp'
        ),
    )
)
# Main menu: the envelope icon of the mailbox
MENU_GOTO_MAIL = Asset(
    path=_path_, name='MENU_GOTO_MAIL',
    button=(210, 88, 260, 128),
    match=Template.match_template_luma_glyph,
    similarity=0.72,
    template=lambda: (
        Template(
            area=(222, 100, 248, 119), color=(158, 167, 181)
            # source='~hud_tl_spiral_open.webp'
        ),
    )
)
# Main menu: the label 商城 of the shop entry
MENU_GOTO_SHOP = Asset(
    path=_path_, name='MENU_GOTO_SHOP',
    button=(840, 515, 950, 560),
    match=Template.match_template_luma_glyph,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(868, 524, 916, 552), color=(80, 81, 82)
            # source='~s02.webp'
        ),
        Template(
            lang='jp', area=(848, 522, 935, 553), color=(48, 49, 51)
            # source='~042_menu2.webp'
        ),
    )
)
# Shop: the title 商城 at the top left
SHOP_CHECK = Asset(
    path=_path_, name='SHOP_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 26, 120, 52), color=(205, 200, 186)
            # source='~shop_open.webp'
        ),
        Template(
            lang='jp', area=(34, 18, 171, 59), color=(208, 199, 179)
            # source='~page_shop.webp'
        ),
    )
)
# Shop 初见赠礼: the label 可领取 of a day card of a bought pack, the reward of the day is free
SHOP_DAY_CLAIM = Asset(
    path=_path_, name='SHOP_DAY_CLAIM',
    search=(460, 480, 1220, 535),
    template=lambda: (
        Template(
            area=(737, 498, 781, 515), color=(167, 138, 105)
            # source='~shop_chujian.webp'
        ),
    )
)
# Shop: the X of the dialog of a pack, opened by the button of its card
SHOP_DIALOG_CLOSE = Asset(
    path=_path_, name='SHOP_DIALOG_CLOSE',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(1174, 178, 1202, 206), color=(99, 97, 98)
            # source='~live_shop_end.webp'
        ),
    )
)
# Shop: the gold button 免费领取 of a free pack, the only shop button ever clicked besides 可领取
SHOP_FREE_CLAIM = Asset(
    path=_path_, name='SHOP_FREE_CLAIM',
    search=(430, 140, 1220, 630),
    template=lambda: (
        Template(
            area=(690, 252, 752, 270), color=(185, 164, 101)
            # source='~shop_t2_s3.webp'
        ),
        Template(
            lang='jp', area=(1066, 249, 1152, 270), color=(199, 176, 100)
            # source='~jp_shopfree.webp'
        ),
    )
)
# Shop: the bottom tab I 新星优荐, not selected. Above the UID at the bottom left
SHOP_GOTO_FEATURED = Asset(
    path=_path_, name='SHOP_GOTO_FEATURED',
    search=(0, 665, 1280, 712),
    template=lambda: (
        Template(
            area=(168, 680, 220, 693), color=(96, 87, 71)
            # source='~shop_t2.webp'
        ),
        Template(
            lang='jp', area=(160, 677, 227, 700), color=(217, 192, 131)
            # source='~page_shop.webp'
        ),
    )
)
# Shop: the bottom tab II 甄选星品, not selected
SHOP_GOTO_GIFT = Asset(
    path=_path_, name='SHOP_GOTO_GIFT',
    search=(0, 665, 1280, 712),
    template=lambda: (
        Template(
            area=(424, 682, 478, 697), color=(80, 75, 69)
            # source='~shop_open.webp'
        ),
        Template(
            lang='jp', area=(420, 677, 488, 701), color=(65, 61, 57)
            # source='~page_shop.webp'
        ),
    )
)
# Shop: the bottom tab I 新星优荐, selected (gold). Above the UID at the bottom left
SHOP_TAB_FEATURED_ON = Asset(
    path=_path_, name='SHOP_TAB_FEATURED_ON',
    search=(0, 665, 1280, 712),
    template=lambda: (
        Template(
            area=(168, 680, 220, 693), color=(197, 169, 106)
            # source='~shop_open.webp'
        ),
        Template(
            lang='jp', area=(160, 677, 227, 700), color=(217, 192, 131)
            # source='~page_shop.webp'
        ),
    )
)
# Shop: the bottom tab II 甄选星品, selected (gold)
SHOP_TAB_GIFT_ON = Asset(
    path=_path_, name='SHOP_TAB_GIFT_ON',
    search=(0, 665, 1280, 712),
    template=lambda: (
        Template(
            area=(424, 682, 478, 697), color=(195, 166, 103)
            # source='~shop_t2.webp'
        ),
        Template(
            frame=2, area=(189, 682, 243, 697), color=(195, 166, 103)
            # source='~shop_tab2_sub4_daily.webp'
        ),
        Template(
            lang='jp', area=(419, 675, 490, 703), color=(61, 57, 53)
            # source='~jp_ac_9b8aead3.webp'
        ),
    )
)
# Sign-in page 来自星海的礼赠: the title part 的礼赠
SIGNIN_CHECK = Asset(
    path=_path_, name='SIGNIN_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(248, 132, 353, 170), color=(167, 209, 231)
            # source='~events_xinghai_gift.webp'
        ),
    )
)
# Logo 奇波侦查队 of the kibo survey event tab
SURVEY_CHECK = Asset(
    path=_path_, name='SURVEY_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(850, 150, 1150, 228), color=(189, 179, 161)
            # source='~s03_survey.webp'
        ),
    )
)
