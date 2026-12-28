from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/lock'

# The padlock on the round button of the page 宝箱开锁, the button that stops the key
LOCK_CHECK = Asset(
    path=_path_, name='LOCK_CHECK',
    search=(619, 534, 662, 586),
    button=(606, 526, 674, 594),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(625, 540, 656, 580), color=(225, 225, 226)
            # source='~chest_lock_masked.webp'
        ),
    )
)
# The thin white X at the top right of the page 宝箱开锁
LOCK_CLOSE = Asset(
    path=_path_, name='LOCK_CLOSE',
    search=(1215, 15, 1260, 60),
    button=(1222, 22, 1253, 53),
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(1221, 21, 1254, 54), color=(214, 214, 214)
            # source='~chest_lock_masked.webp'
        ),
    )
)
# The ring of the key that runs up and down beside the bar of 宝箱开锁
LOCK_KEY = Asset(
    path=_path_, name='LOCK_KEY',
    search=(862, 82, 932, 640),
    match=Template.match_template_luma,
    similarity=0.65,
    template=lambda: (
        Template(
            area=(866, 246, 928, 308), color=(197, 199, 198)
            # source='~chest_lock_masked.webp'
        ),
    )
)
