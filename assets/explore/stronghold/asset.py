from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/stronghold'

# PL20090 action 124 at the confirmed treasure position
MG_NEST_QUESTION = Asset(
    path=_path_, name='MG_NEST_QUESTION',
    search=(776, 343, 850, 386),
    match=Template.match_template_luma,
    similarity=0.95,
    template=lambda: (
        Template(
            area=(787, 353, 839, 376), color=(210, 214, 219)
            # source='~nest_question_masked.webp'
        ),
    )
)
