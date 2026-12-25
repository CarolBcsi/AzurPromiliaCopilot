import json

import pytest

from module.config.config_file import ConfigFile


def test_missing(tmp_path):
    file = ConfigFile('apc', 'teleports', folder=str(tmp_path))
    assert file.file == str(tmp_path / 'apc.teleports.json')
    assert not file.exists()
    assert file.load() == {}


def test_missing_is_told_once(tmp_path, monkeypatch):
    # Every new config has none of them: 46 warnings on its first day (JP 12-25)
    lines = []
    monkeypatch.setattr('module.config.config_file.MISSING_TOLD', set())
    monkeypatch.setattr('module.config.config_file.logger.info', lines.append)
    monkeypatch.setattr('module.config.config_file.logger.warning', lambda text: pytest.fail(text))
    for _ in range(3):
        ConfigFile('apc', 'kibo_catch', folder=str(tmp_path)).load()
    ConfigFile('alt', 'kibo_catch', folder=str(tmp_path)).load()
    assert lines == ['ConfigFile(apc.kibo_catch) is not there yet', 'ConfigFile(alt.kibo_catch) is not there yet']


def test_save_load(tmp_path):
    file = ConfigFile('apc', 'teleports', folder=str(tmp_path))
    file.save({'locked': {'1000003': 1796172000}, 'version': 5})
    # The version of the file, not the one in the data
    assert json.loads((tmp_path / 'apc.teleports.json').read_text()) == {
        'version': 1, 'locked': {'1000003': 1796172000}}
    assert file.load() == {'version': 1, 'locked': {'1000003': 1796172000}}
    # Atomic: no tmp file left
    assert sorted(p.name for p in tmp_path.iterdir()) == ['apc.teleports.json']
    # Another config, another file
    assert ConfigFile('alt', 'teleports', folder=str(tmp_path)).load() == {}


def test_version_and_broken(tmp_path):
    ConfigFile('apc', 'codex', folder=str(tmp_path)).save({'entries': [1, 2]})
    # A new format is not read from an old file
    assert ConfigFile('apc', 'codex', version=2, folder=str(tmp_path)).load() == {}
    # A file from before ConfigFile, without a version: the first format
    (tmp_path / 'apc.walk_100000.json').write_text('{"plane": 100000, "cell": 2}')
    assert ConfigFile('apc', 'walk_100000', folder=str(tmp_path)).load() == {'plane': 100000, 'cell': 2}
    assert ConfigFile('apc', 'walk_100000', version=2, folder=str(tmp_path)).load() == {}
    (tmp_path / 'apc.codex.json').write_text('{"version": 1, "entr')
    assert ConfigFile('apc', 'codex', folder=str(tmp_path)).load() == {}
    (tmp_path / 'apc.codex.json').write_text('[1, 2]')
    assert ConfigFile('apc', 'codex', folder=str(tmp_path)).load() == {}


def test_texts(tmp_path):
    file = ConfigFile('apc', 'needs', folder=str(tmp_path))
    file.save({'names': ['普通狼椒']})
    assert '普通狼椒' in (tmp_path / 'apc.needs.json').read_text(encoding='utf-8')
    assert file.load()['names'] == ['普通狼椒']


def test_config_object(tmp_path):
    from module.config.config import Config
    file = ConfigFile(Config('template'), 'route', folder=str(tmp_path))
    assert file.file == str(tmp_path / 'template.route.json')
