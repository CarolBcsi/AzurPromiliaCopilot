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
