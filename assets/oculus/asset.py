from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/oculus'

# 本区域星律已全部收集 the grey button once every level of the region is paid
OCULUS_ALL_DONE = Asset(
    path=_path_, name='OCULUS_ALL_DONE',
    template=lambda: (
        Template(
            area=(254, 512, 433, 531), color=(163, 163, 162)
            # source='~oc_panel_after.webp'
        ),
        Template(
            lang='jp', area=(243, 514, 438, 527), color=(152, 152, 148)
            # source='~jp_oculus_panel.webp'
        ),
    )
)
# 织补星律 the title of the offering panel a 星脉节点 opens
OCULUS_CHECK = Asset(
    path=_path_, name='OCULUS_CHECK',
    template=lambda: (
        Template(
            area=(196, 158, 260, 178), color=(79, 72, 68)
            # source='~oculus_ui.webp'
        ),
        Template(
            lang='jp', area=(197, 152, 302, 170), color=(97, 91, 86)
            # source='~jp_oculus_panel.webp'
        ),
    )
)
# The X at the top right of the offering panel, back to the world
OCULUS_CLOSE = Asset(
    path=_path_, name='OCULUS_CLOSE',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1148, 142, 1180, 174), color=(96, 104, 102)
            # source='~oculus_ui.webp'
        ),
    )
)
# 全部提交 the yellow button that submits every 星律 of the region held
OCULUS_SUBMIT = Asset(
    path=_path_, name='OCULUS_SUBMIT',
    button=(240, 503, 450, 541),
    template=lambda: (
        Template(
            area=(305, 510, 380, 532), color=(206, 178, 92)
            # source='~oculus_ui.webp'
        ),
        Template(
            lang='jp', area=(300, 512, 386, 532), color=(204, 175, 91)
            # source='~jp_oculus_submit.webp'
        ),
    )
)
