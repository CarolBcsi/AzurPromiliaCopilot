import json
import os

from module.config.config_file import ConfigFile
from tasks.explore.report import (
    collect_plane_report,
    export_explore_report,
    render_explore_map,
)
from tasks.map.route.extra import scenic_targets
from tasks.map.route.record import RouteRecord
from tasks.map.route.target import select_targets


def test_collect_plane_report_counts_and_exp(tmp_path):
    rec = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
    rec.done(select_targets(100000, categories=['astraxiom'])[0])
    rec.done(select_targets(100000, categories=['wumi'])[0])
    rec.done(scenic_targets(100000)[0])
    rec.done(select_targets(100000, categories=['kibo_puzzle'])[0])

    rep = collect_plane_report(100000, rec)
    assert rep.plane == 100000
    assert rep.name == '新芽山谷'
    assert rep.categories['astraxiom'].done == 1
    assert rep.categories['astraxiom'].total == 59
    assert rep.categories['wumi'].done == 1
    assert rep.categories['scenic'].done == 1
    assert rep.categories['puzzle'].done == 1
    # 15 + 15 + 10 + 10 = 50 exploration EXP
    assert rep.explore_exp_earned == 50
    assert rep.core_done == 3
    assert rep.core_total == 109
    assert rep.to_dict()['core_pct'] == rep.core_pct


def test_render_explore_map_and_export_report(tmp_path):
    rec = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
    rec.done(select_targets(200000, categories=['wumi'])[0])
    img, rep = render_explore_map(200000, rec, width=800)
    assert img.ndim == 3 and img.shape[1] == 800 and img.shape[2] == 3
    assert img.shape[0] > 400
    assert rep.categories['wumi'].done == 1

    out_dir = tmp_path / 'explore_out'
    summary = export_explore_report(config_name='apc', out_dir=str(out_dir), planes=(200000,), width=640)
    assert os.path.exists(summary['files']['200000'])
    assert os.path.exists(summary['summary_file'])
    loaded = json.loads((out_dir / 'apc_summary.json').read_text(encoding='utf-8'))
    assert '200000' in loaded['planes']
