from types import SimpleNamespace

from alasio.assets.model.parser import AssetParser

from dev_tools.asset import AlasioAssetFolder, AssetFolder, MetaAsset, MetaTemplate


def _render(root, folder_type, templates):
    folder = folder_type(SimpleNamespace(root=str(root)), 'assets/test')
    folder.assets['TITLE'] = MetaAsset(path=folder.path, name='TITLE', search=(910, 47, 1111, 108),
                                       templates=templates)
    folder.asset_codegen()
    return (root / 'assets/test/asset.py').read_text(encoding='utf-8')


def test_template_overrides_survive_folder_regeneration(tmp_path):
    templates = (
        MetaTemplate(area=(935, 60, 1086, 86), color=(173, 182, 187), source='~title.webp'),
        MetaTemplate(lang='jp', area=(860, 60, 1162, 88), color=(183, 195, 201),
                     search=(848, 48, 1174, 100), source='~title_jp.webp'),
        MetaTemplate(lang='jp', frame=2, area=(860, 60, 1162, 88), color=(182, 194, 200),
                     button=(910, 55, 960, 85), match='Template.match_template_luma',
                     similarity=.81, colordiff=0, source='~title_jp_2.webp'),
    )
    code = _render(tmp_path, AssetFolder, templates)
    compile(code, 'asset.py', 'exec')
    asset, = AssetParser(code).parse_assets()
    assert tuple(asset.search) == (910, 47, 1111, 108)
    assert asset.templates == templates
    assert 'match=Template.match_template_luma' in code
    assert _render(tmp_path / 'again', AssetFolder, asset.templates) == code


def test_ordinary_templates_keep_alasio_output(tmp_path):
    templates = (MetaTemplate(area=(12, 24, 48, 60), color=(10, 20, 30), source='~plain.webp'),)
    original = _render(tmp_path / 'original', AlasioAssetFolder, templates)
    assert _render(tmp_path / 'current', AssetFolder, templates) == original
