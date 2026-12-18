from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kibo_skill'

CODEX_DETAIL_CHECK = Asset(
    path=_path_, name='CODEX_DETAIL_CHECK',
    template=lambda: (
        Template(
            area=(908, 296, 940, 312), color=(106, 107, 106)
            # source='~232319_detail8.webp'
        ),
        Template(
            lang='jp', area=(910, 296, 942, 312), color=(106, 106, 106)
            # source='~kiboskill_1b_detail_task_partial.webp'
        ),
    )
)
# The empty kibo place beside a member of 快捷编队, a rabbit with a plus
KIBO_SLOT_EMPTY = Asset(
    path=_path_, name='KIBO_SLOT_EMPTY',
    search=(470, 155, 950, 220),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(492, 172, 520, 200), color=(185, 191, 196)
            # source='~024258_k1b.webp'
        ),
    )
)
