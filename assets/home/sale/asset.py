from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/sale'

# Sale view: inventory heading
HOME_SALE_BAG = Asset(
    path=_path_, name='HOME_SALE_BAG',
    search=(439, 122, 545, 159),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(448, 130, 536, 151), color=(165, 158, 145)
            # source='~sale-guide-reference.webp'
        ),
    )
)
# Sale view: right end of the yellow sale button
HOME_SALE_CONFIRM = Asset(
    path=_path_, name='HOME_SALE_CONFIRM',
    search=(1164, 582, 1203, 620),
    button=(1032, 574, 1101, 587),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1173, 590, 1194, 612), color=(240, 215, 149)
            # source='~sale-guide-reference.webp'
        ),
    )
)
# Sale view: empty-cart instruction
HOME_SALE_EMPTY = Asset(
    path=_path_, name='HOME_SALE_EMPTY',
    search=(926, 170, 1133, 209),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(935, 178, 1124, 201), color=(185, 179, 165)
            # source='~sale-guide-reference.webp'
        ),
    )
)
# Sale view: maximum mode with green tick
HOME_SALE_MAX = Asset(
    path=_path_, name='HOME_SALE_MAX',
    search=(663, 123, 768, 163),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(672, 131, 759, 155), color=(178, 179, 163)
            # source='~sale-guide-reference.webp'
        ),
    )
)
# Sale view: turn on sorting by markup
HOME_SALE_SORT_ENABLE = Asset(
    path=_path_, name='HOME_SALE_SORT_ENABLE',
    search=(763, 599, 812, 635),
    button=(760, 605, 815, 630),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(772, 607, 803, 627), color=(184, 181, 176)
            # source='~sale-guide-reference.webp'
        ),
    )
)
# Sale view: right panel title
HOME_SALE_TITLE = Asset(
    path=_path_, name='HOME_SALE_TITLE',
    search=(926, 104, 1030, 142),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(935, 112, 1021, 134), color=(171, 165, 150)
            # source='~sale-guide-reference.webp'
        ),
    )
)
