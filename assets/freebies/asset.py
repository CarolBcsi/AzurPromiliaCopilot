from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/freebies'

# Events page: the header 活动 at the top left
EVENT_CHECK = Asset(
    path=_path_, name='EVENT_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(40, 22, 120, 52), color=(203, 205, 208)
            # source='~menu_events.webp'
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
# Mailbox: the title 邮箱
MAIL_CHECK = Asset(
    path=_path_, name='MAIL_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(861, 82, 904, 104), color=(135, 137, 137)
            # source='~menu_mail.webp'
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
    )
)
# Main menu: the envelope icon of the mailbox
MENU_GOTO_MAIL = Asset(
    path=_path_, name='MENU_GOTO_MAIL',
    button=(210, 88, 260, 128),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(222, 100, 248, 119), color=(158, 167, 181)
            # source='~hud_tl_spiral_open.webp'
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
