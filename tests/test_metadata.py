"""Synthetic projections only; no raw client files, configuration, or devices."""

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from module.metadata import MetadataCatalog, MetadataError, normalize_term
from tools.import_metadata import main

CLIENT = "test-client-1"
RESOURCES = {"default_package": "101", "raw_base_package": "202"}
ROOT = Path(__file__).resolve().parents[1]


def test_apc_metadata_command_does_not_acquire_device_lock(export, monkeypatch, capsys):
    import apc
    import fcntl
    def forbidden(*args, **kwargs):
        raise AssertionError("metadata must not acquire device locks")
    monkeypatch.setattr(fcntl, "flock", forbidden)
    monkeypatch.setattr(sys, "argv", ["apc.py", "metadata", str(export),
                                     "--expected-client-version", CLIENT,
                                     "--expected-resource-versions", json.dumps(RESOURCES),
                                     "--dataset", "stages", "--search", "Trial II"])
    assert apc.main() == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed["records"][0]["id"] == "stage:1"
    assert observed["authorizes_combat"] is False


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=True), encoding="utf-8")


def manifest_at(root):
    return json.loads((root / "manifest.json").read_text())


def set_manifest(root, manifest):
    write_json(root / "manifest.json", manifest)


def replace_file(root, name, value=None, *, raw=None):
    if raw is None:
        raw = json.dumps(value, ensure_ascii=True).encode("utf-8")
    (root / name).write_bytes(raw)
    manifest = manifest_at(root)
    manifest["files"][name] = {"path": name, "sha256": hashlib.sha256(raw).hexdigest(),
                                "size_bytes": len(raw)}
    set_manifest(root, manifest)


@pytest.fixture
def export(tmp_path):
    root = tmp_path / "export"
    datasets = {
        "items.json": [{"id": "0001", "name": "Herb", "icon_ref": "icon:herb",
                        "keywords": ["Green Herb"], "aliases": ["\u836f\u8349"]}],
        "stages.json": [
            {"id": "stage:1", "name": "Trial II", "difficulty": "II", "keywords": ["Trial"],
             "cost": 9999, "source_cost": [{"amount": "9999"}], "controls": {"attack": [1, 2]},
             "supported": True, "enabled": True, "default_enabled": True},
            {"id": "stage:2", "name_id": "name:2", "difficulty": 3, "keywords": ["Trial"]}],
        "rewards.json": [{"id": "reward:1", "name": "Herb", "item_id": "0001"}],
        "icons.json": [{"id": "icon:herb", "name": "Herb icon", "icon_ref": "ui/herb"}],
        "text/zh-CN.json": {"name:2": "Trial III"},
        "issues.json": [{"code": "unresolved_icon", "message": "Synthetic issue"}],
    }
    files = {}
    for name, value in datasets.items():
        path = root / name
        write_json(path, value)
        data = path.read_bytes()
        files[name] = {"path": name, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
    set_manifest(root, {"schema_version": 1, "source": {
        "kind": "local_client", "client_version": CLIENT, "resource_versions": RESOURCES,
        "commit": "a" * 40}, "files": files})
    return root


def load(export, **kwargs):
    return MetadataCatalog.load(export, CLIENT, RESOURCES, **kwargs)


def historical(export, *, unknown=False):
    manifest = manifest_at(export)
    manifest["source"]["kind"] = "historical_dump"
    if unknown:
        manifest["source"].update(client_version=None, resource_versions={})
    set_manifest(export, manifest)


def test_complete_catalog_lookups_and_json_summary(export):
    catalog = load(export)
    assert catalog.runtime_compatible
    assert catalog.require_runtime() is None
    assert catalog.source["resource_versions"] == RESOURCES
    assert catalog.get("items", "0001")["icon_ref"] == "icon:herb"
    assert catalog.get("items", "1") is None
    assert catalog.get("stages", "stage:2")["name"] == "Trial III"
    assert catalog.get("stages", "stage:1")["difficulty"] == "II"
    assert catalog.text == {"name:2": "Trial III"}
    assert catalog.issues[0]["code"] == "unresolved_icon"
    summary = json.loads(json.dumps(catalog.summary()))
    assert summary["counts"] == {"items": 1, "stages": 2, "rewards": 1, "icons": 1}
    assert summary["issue_count"] == summary["text_count"] == 1
    assert summary["authorizes_combat"] is False


def test_search_is_exact_or_normalized_preserves_ambiguity(export):
    catalog = load(export)
    assert normalize_term(" \uff34\uff32\uff29\uff21\uff2c\u3000\u2161 ") == "trialii"
    assert [row["id"] for row in catalog.search(" \uff34\uff52\uff49\uff41\uff4c \u2161 ")] == ["stage:1"]
    assert catalog.search("trial ii", normalized=False) == []
    assert len(catalog.search("Trial II", normalized=False)) == 1
    assert len(catalog.search("Trial")) == 2
    assert len(catalog.search("Herb")) == 2
    assert len(catalog.search("Herb", "items")) == 1
    assert catalog.search("\u836f\u8349")[0]["id"] == "0001"
    assert catalog.search("stage:1")[0]["difficulty"] == "II"
    for term in ("Tria", "Tral II", "trial-i i", "", " \t "):
        assert catalog.search(term) == []
    assert catalog.keyword_registry["trial"] == [
        {"dataset": "stages", "id": "stage:1"}, {"dataset": "stages", "id": "stage:2"}]


def test_lookup_does_not_expose_control_or_cost_fields_and_copies_results(export):
    catalog = load(export)
    stage = catalog.get("stages", "stage:1")
    assert not {"cost", "source_cost", "controls", "supported", "enabled", "default_enabled"} & stage.keys()
    stage["supported"] = True
    stage["keywords"].append("forged")
    catalog.source["resource_versions"].clear()
    catalog.text.clear()
    catalog.issues.clear()
    catalog.records("stages")[0]["name"] = "forged"
    catalog.search("Trial")[0]["name"] = "forged"
    catalog.keyword_registry["trial"].clear()
    assert catalog.search("forged") == []
    assert catalog.get("stages", "stage:1")["name"] == "Trial II"
    assert catalog.source["resource_versions"] == RESOURCES
    assert catalog.text and catalog.issues and catalog.keyword_registry["trial"]
    with pytest.raises(AttributeError):
        catalog.runtime_compatible = True


def test_historical_rejected_by_default_even_with_matching_versions(export):
    historical(export)
    with pytest.raises(MetadataError, match="offline preview"):
        load(export)
    catalog = load(export, allow_historical=True)
    assert not catalog.runtime_compatible
    assert catalog.search("Trial")
    catalog.source["kind"] = "local_client"
    with pytest.raises(MetadataError, match="offline preview"):
        catalog.require_runtime()


def test_unknown_historical_versions_allowed_only_for_explicit_preview(export):
    historical(export, unknown=True)
    catalog = MetadataCatalog.load(export, None, None, allow_historical=True)
    assert not catalog.runtime_compatible
    with pytest.raises(MetadataError, match="client version mismatch"):
        load(export, allow_historical=True)


@pytest.mark.parametrize("client,resources,message", [
    ("other", RESOURCES, "client version mismatch"),
    (CLIENT, {"default_package": "101"}, "resource version mismatch"),
    (CLIENT, {**RESOURCES, "extra": "1"}, "resource version mismatch"),
    (CLIENT, {**RESOURCES, "default_package": "999"}, "resource version mismatch"),
    (None, RESOURCES, "explicit expected"), (CLIENT, None, "explicit expected"),
    (CLIENT, {}, "explicit expected"), (1, RESOURCES, "explicit expected"),
    (CLIENT, {"default_package": 101}, "version strings"),
])
def test_versions_fail_closed_even_with_historical_flag(export, client, resources, message):
    with pytest.raises(MetadataError, match=message):
        MetadataCatalog.load(export, client, resources, allow_historical=True)


@pytest.mark.parametrize("schema", [None, "1", True, 1.0, 0, 2])
def test_schema_version_is_exact_integer_one(export, schema):
    manifest = manifest_at(export)
    manifest["schema_version"] = schema
    set_manifest(export, manifest)
    with pytest.raises(MetadataError, match="schema_version"):
        load(export)


@pytest.mark.parametrize("field,value", [
    ("kind", "other"), ("client_version", None), ("client_version", 12),
    ("resource_versions", {}), ("resource_versions", []),
    ("resource_versions", {"default_package": True}), ("commit", 123),
])
def test_invalid_source_provenance(export, field, value):
    manifest = manifest_at(export)
    manifest["source"][field] = value
    set_manifest(export, manifest)
    with pytest.raises(MetadataError):
        load(export)


@pytest.mark.parametrize("field", ["kind", "client_version", "resource_versions", "commit"])
def test_missing_source_fields(export, field):
    manifest = manifest_at(export)
    del manifest["source"][field]
    set_manifest(export, manifest)
    with pytest.raises(MetadataError):
        load(export)


def test_checks_every_listed_file_including_non_datasets(export):
    replace_file(export, "extra.bin", raw=b"private synthetic bytes")
    assert load(export).runtime_compatible
    (export / "extra.bin").write_bytes(b"PRIVATE synthetic bytes")
    with pytest.raises(MetadataError, match="SHA256 mismatch"):
        load(export)


@pytest.mark.parametrize("change", ["size", "hash", "missing", "unlisted"])
def test_corrupt_missing_and_unlisted_datasets(export, change):
    if change == "size":
        (export / "items.json").write_bytes(b"[]")
    elif change == "hash":
        path = export / "items.json"
        path.write_bytes(path.read_bytes().replace(b"Herb", b"herb"))
    elif change == "missing":
        (export / "items.json").unlink()
    else:
        manifest = manifest_at(export)
        del manifest["files"]["items.json"]
        set_manifest(export, manifest)
    with pytest.raises(MetadataError):
        load(export)


@pytest.mark.parametrize("field,value", [
    ("sha256", "x" * 64), ("sha256", "0" * 63), ("sha256", None),
    ("size_bytes", -1), ("size_bytes", True), ("size_bytes", "42"),
])
def test_invalid_integrity_fields(export, field, value):
    manifest = manifest_at(export)
    manifest["files"]["items.json"][field] = value
    set_manifest(export, manifest)
    with pytest.raises(MetadataError):
        load(export)


@pytest.mark.parametrize("path", [
    "../items.json", "/etc/passwd", "text/../../items.json", "./items.json",
    "text/../items.json", "text//zh-CN.json", "C:/items.json", "..\\items.json", "", None, "a\0b",
])
def test_relative_paths_cannot_escape_or_be_ambiguous(export, path):
    manifest = manifest_at(export)
    manifest["files"]["items.json"]["path"] = path
    set_manifest(export, manifest)
    with pytest.raises(MetadataError, match="relative file path"):
        load(export)


@pytest.mark.parametrize("target", ["manifest.json", "items.json", "text"])
def test_external_symlinks_rejected(export, target):
    path = export / target
    outside = export.parent / path.name
    path.rename(outside)
    path.symlink_to(outside, target_is_directory=outside.is_dir())
    with pytest.raises(MetadataError, match="escapes export"):
        load(export)


def test_duplicate_paths_rejected_and_mapping_keys_are_not_dataset_names(export):
    manifest = manifest_at(export)
    manifest["files"] = {str(i): entry for i, entry in enumerate(manifest["files"].values())}
    set_manifest(export, manifest)
    assert load(export).get("items", "0001")
    manifest["files"]["duplicate"] = copy.deepcopy(manifest["files"]["0"])
    set_manifest(export, manifest)
    with pytest.raises(MetadataError, match="duplicate"):
        load(export)


@pytest.mark.parametrize("dataset,value", [
    ("items.json", {}), ("items.json", [1]), ("items.json", [{"id": 1}]),
    ("items.json", [{"id": True}]), ("items.json", [{"id": " "}]),
    ("items.json", [{"id": "x"}, {"id": "x"}]), ("items.json", [{"name": "missing id"}]),
    ("rewards.json", [{"id": 12}]), ("icons.json", [{"id": 12}]),
    ("stages.json", [{"id": "x", "difficulty": True}]),
    ("stages.json", [{"id": "x", "name": {"zh-CN": "name"}}]),
    ("stages.json", [{"id": "x", "icon_ref": 1}]),
    ("stages.json", [{"id": "x", "name_id": 1}]),
    ("stages.json", [{"id": "x", "keywords": "keyword"}]),
    ("stages.json", [{"id": "x", "aliases": [1]}]),
    ("text/zh-CN.json", []), ("text/zh-CN.json", {"id": 1}),
    ("issues.json", {}), ("issues.json", ["issue"]), ("issues.json", [{"id": 1}]),
])
def test_dataset_shapes_and_string_ids(export, dataset, value):
    replace_file(export, dataset, value)
    with pytest.raises(MetadataError):
        load(export)


@pytest.mark.parametrize("raw", [
    b'[{"id":"a","id":"b"}]', b'[{"id":"a","cost":NaN}]',
    b'[{"id":"a","cost":Infinity}]', b'[{"id":"a","cost":1e999}]', b'\xff', b'{',
])
def test_invalid_json_rejected_after_integrity_verification(export, raw):
    replace_file(export, "items.json", raw=raw)
    with pytest.raises(MetadataError, match="invalid JSON"):
        load(export)


def test_empty_datasets_and_unknown_names(export):
    for name in ("items", "stages", "rewards", "icons", "issues"):
        replace_file(export, name + ".json", [])
    replace_file(export, "text/zh-CN.json", {})
    catalog = load(export)
    assert catalog.search("any") == []
    assert catalog.keyword_registry == {}
    assert catalog.get("items", "missing") is None
    for operation in (lambda: catalog.get("bad", "x"), lambda: catalog.get("items", 1),
                      lambda: catalog.search(1), lambda: catalog.search("x", "bad")):
        with pytest.raises(MetadataError):
            operation()


def cli_args(export):
    return [str(export), "--expected-client-version", CLIENT,
            "--expected-resource-versions", json.dumps(RESOURCES)]


def test_cli_read_only_summary_search_and_id(export, capsys):
    before = {path: path.read_bytes() for path in export.rglob("*") if path.is_file()}
    assert main(cli_args(export)) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["stages"] == 2
    assert main([*cli_args(export), "--search", "Trial", "--limit", "1"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["truncated"] and result["total"] == 2 and len(result["records"]) == 1
    assert main([*cli_args(export), "--dataset", "items", "--id", "0001"]) == 0
    assert json.loads(capsys.readouterr().out)["records"][0]["id"] == "0001"
    assert before == {path: path.read_bytes() for path in export.rglob("*") if path.is_file()}


def test_cli_preview_and_errors(export, capsys):
    assert main([str(export)]) == 1
    assert "explicit expected" in json.loads(capsys.readouterr().err)["error"]
    historical(export, unknown=True)
    assert main([str(export), "--allow-historical", "--dataset", "stages"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert not result["runtime_compatible"] and not result["authorizes_combat"]
    for args in (["--id", "1"], ["--limit", "0"]):
        assert main([str(export), *args]) == 1
        assert not json.loads(capsys.readouterr().err)["ok"]


def test_direct_cli_works_without_site_packages_or_adb(export, tmp_path):
    result = subprocess.run([sys.executable, "-B", "-S", str(ROOT / "tools/import_metadata.py"),
                             *cli_args(export)], cwd=tmp_path, capture_output=True, text=True,
                            check=False, timeout=10)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["runtime_compatible"]


def test_import_and_load_never_import_device_or_combat(export, tmp_path):
    script = """
import sys
class BlockRuntime:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'adb', 'adbutils', 'alasio', 'cv2', 'numpy'} or fullname in {
            'module.device', 'module.combat', 'module.main', 'module.config'}:
            raise AssertionError('runtime import attempted: ' + fullname)
sys.meta_path.insert(0, BlockRuntime())
sys.path.insert(0, sys.argv[1])
from module.metadata import MetadataCatalog
catalog = MetadataCatalog.load(sys.argv[2], 'test-client-1',
                               {'default_package': '101', 'raw_base_package': '202'})
assert catalog.search('Trial')
assert not catalog.summary()['authorizes_combat']
"""
    result = subprocess.run([sys.executable, "-B", "-S", "-c", script, str(ROOT), str(export)],
                            cwd=tmp_path, capture_output=True, text=True, check=False, timeout=10)
    assert result.returncode == 0, result.stderr


def test_namespaced_projection_keys_shared_ids_and_text_provenance(export):
    source = manifest_at(export)["source"]
    replace_file(export, "items.json", [
        {"key": "common_item:1", "id": "1", "name_ref": "text:common_item:1", "name": None,
         "icon_ref": "icon:common_item:1:icon:0", "source": source, "raw": {"id": 1}},
        {"key": "currency:1", "id": "1", "name": "Coins", "source": source}])
    replace_file(export, "text/zh-CN.json", {
        "text:common_item:1": {"key": "text:common_item:1", "id": "1", "value": "Herb",
                               "locale": "zh-CN", "source": source, "raw": {"id": 1}}})
    replace_file(export, "icons.json", [{"key": "icon:common_item:1:icon:0", "id": "1",
                                          "reference": "ui/herb", "reference_kind": "path",
                                          "safe_relative_path": True, "source": source}])
    catalog = load(export)
    herb = catalog.get("items", "common_item:1")
    assert herb["name"] == "Herb" and herb["id"] == "1"
    assert "raw" not in herb
    assert catalog.get("icons", herb["icon_ref"])["reference"] == "ui/herb"
    assert catalog.text["text:common_item:1"] == "Herb"
    assert len(catalog.search("1", "items")) == 2
    assert catalog.search("common_item:1", "items") == [{"dataset": "items", **herb}]
    assert catalog.keyword_registry["herb"][0] == {"dataset": "items", "key": "common_item:1", "id": "1"}
    with pytest.raises(MetadataError, match="ambiguous"):
        catalog.get("items", "1")


@pytest.mark.parametrize("dataset,value", [
    ("items.json", [{"key": 1, "id": "1"}]),
    ("items.json", [{"key": "same", "id": "1"}, {"key": "same", "id": "2"}]),
    ("items.json", [{"id": "1", "names": []}]),
    ("icons.json", [{"id": "1", "reference": 1}]),
    ("text/zh-CN.json", {"x": {"id": 1, "value": "name"}}),
    ("text/zh-CN.json", {"x": {"id": "1", "key": "y", "value": "name"}}),
    ("text/zh-CN.json", {"x": {"id": "1", "locale": "en-US", "value": "name"}}),
    ("text/zh-CN.json", {"x": {"id": "1", "value": None}}),
])
def test_projection_key_and_text_validation(export, dataset, value):
    replace_file(export, dataset, value)
    with pytest.raises(MetadataError):
        load(export)


@pytest.mark.parametrize("dataset", ["items.json", "stages.json", "rewards.json", "icons.json",
                                      "issues.json", "text/zh-CN.json"])
def test_historical_records_cannot_hide_in_local_client_envelope(export, dataset):
    source = {**manifest_at(export)["source"], "kind": "historical_dump"}
    record = {"id": "1", "value": "name", "source": source}
    replace_file(export, dataset, {"x": record} if dataset.startswith("text/") else [record])
    with pytest.raises(MetadataError, match="record source differs"):
        load(export)


def test_mixed_keyed_and_unkeyed_ids_remain_ambiguous(export):
    replace_file(export, "items.json", [{"id": "1"}, {"key": "currency:1", "id": "1"}])
    catalog = load(export)
    assert len(catalog.search("1")) == 2
    with pytest.raises(MetadataError, match="ambiguous"):
        catalog.get("items", "1")


def test_independent_projector_round_trip_when_available(export, tmp_path):
    # Opt in with PYTHONPATH=/root/AzurPromiliaData; never a runtime dependency.
    projection = pytest.importorskip("promilia_data.projection")
    tables = tmp_path / "tables"
    for table in projection.TABLES:
        write_json(tables / (table + ".json"), [])
    write_json(tables / "common_item.json", [{"id": 1, "name": "Herb", "icon": "ui/herb"}])
    write_json(tables / "currency.json", [{"id": 1, "name": "Coins"}])
    write_json(tables / "dungeon.json", [{"id": 1, "name": "Trial", "diffType": 2,
                                         "needPower": 9999, "lootShowing": "3#1#2|3#1#4"}])
    write_json(tables / "dungeon_entrust.json", [{"id": 1, "name": "Trial", "difficulty": 3,
                                                 "dungeonId": 1, "stamina": 9999}])
    source = manifest_at(export)["source"]
    projected = projection.build_projection(tables, data_version="synthetic-test", source=source)
    for name in ("items", "stages", "rewards", "icons", "issues"):
        replace_file(export, name + ".json", projected[name])
    replace_file(export, "text/zh-CN.json", projected["text"])
    catalog = load(export)
    assert catalog.get("items", "common_item:1")["name"] == "Herb"
    assert len(catalog.search("Trial", "stages")) == 2
    assert len(catalog.records("rewards")) == 2
    assert len(catalog.keyword_registry["1"]) >= 6
    assert catalog.get("stages", "dungeon:1")["difficulty"] == "2"
    assert not {"source_cost", "cost", "supported"} & catalog.get("stages", "dungeon:1").keys()
    assert catalog.text
    with pytest.raises(MetadataError, match="ambiguous"):
        catalog.get("rewards", "1")
