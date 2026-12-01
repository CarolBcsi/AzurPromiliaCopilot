"""Offline catalog tests; private originals are optional, never captured here."""

import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from module import content_catalog as content

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
HISTORICAL = Path(os.environ.get("APC_HISTORICAL_DATA", Path.home() / "game-script-refs/AzurPromiliaData-historical"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=True), encoding="utf-8")
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def data():
    return json.loads(content.CATALOG_PATH.read_text())


def test_observed_stage_names_and_all_eight_unregistered_titles():
    catalog = content.load_catalog()
    expected = {
        ("\u94f6\u5149\u95ea\u95ea", "II"), ("\u7ed3\u6676\u8403\u53d6", "II"),
        ("\u5343\u9524\u767e\u70bc", "II"), ("\u88ab\u963b\u622a\u7684\u8def\u7ebf", "II"),
        ("\u7ba1\u7ba1\u5947\u6ce2\uff0c\u6551\u6551\u8349\u836f", "II"),
        ("\u9010\u98ce\u821e\u6b65", "III"), ("\u987a\u8def\u5e2e\u4e2a\u5fd9", "III"),
        ("\u732a\u738b\u4e89\u9738", "III"), ("\u597d\u673a\u4f1a", "III"),
        ("\u6211\u8e29\u9519\u5730\u65b9\u4e86", "III"), ("\u8ff7\u5e7b\u4e4b\u821e", "III"),
        ("\u6697\u7130\u517d", "I"), ("\u6697\u7130\u517d", "II"),
    }
    rows = catalog.records(kind="stage")
    assert {(r["name"], r["difficulty"]) for r in rows} == expected
    assert sum(r["profile_id"] is None for r in rows) == 8
    assert {r["id"]: r["profile_id"] for r in rows} == {
        "stage:daily_silver:ii": "daily_silver_ii",
        "stage:daily_crystal:ii": None, "stage:daily_temper:ii": None,
        "stage:crisis_blocked_route:ii": None, "stage:crisis_herbs:ii": "crisis_herbs_ii",
        "stage:crisis_wind:iii": "crisis_wind_iii", "stage:crisis_help:iii": None,
        "stage:crisis_boar_king:iii": None, "stage:crisis_opportunity:iii": None,
        "stage:crisis_wrong_place:iii": None, "stage:crisis_illusion:iii": None,
        "stage:weekly_darkflame:i": "weekly_remnant_darkflame_i",
        "stage:weekly_darkflame:ii": "weekly_remnant_darkflame_ii",
    }
    for row in rows:
        assert row["game_ids"] == {}
        assert row["page"] in {"daily_catalog", "crisis_catalog", "weekly_catalog"}
        assert all(catalog.sources[s]["kind"] == "capture" for s in row["source_refs"])


def test_all_observed_activity_names():
    rows = content.load_catalog().records(kind="activity")
    daily = {
        "\u6bcf\u65e5\u767b\u5f55", "\u6d88\u8017200\u70b9\u539f\u521d\u4e4b\u6d41",
        "\u7d2f\u8ba1\u51fb\u8d2530\u4e2a\u654c\u4eba",
        "\u53c2\u4e0e1\u6b21\u4efb\u610f\u6a21\u5f0f\u7684\u5947\u6ce2\u5bf9\u51b3",
        "\u8fdb\u884c1\u6b21\u5bb6\u56ed\u5236\u9020/\u70f9\u996a",
        "\u63d0\u53471\u6b21\u89d2\u8272\u7b49\u7ea7", "\u63d0\u53471\u6b21\u7075\u5b50\u7b49\u7ea7",
        "\u63d0\u53471\u6b21\u5947\u6ce2\u7b49\u7ea7", "\u661f\u7ed31\u53ea\u5947\u6ce2",
        "\u5b8c\u62101\u6b21\u5371\u673a\u8ba8\u4f10",
        "\u51fb\u8d25\u6216\u661f\u7ed31\u53ea\u5934\u76ee\u6216\u7279\u5f02\u4f53\u5947\u6ce2",
    }
    weekly = {
        "\u7d2f\u8ba1\u767b\u5f555\u5929", "\u6d88\u80171000\u70b9\u539f\u521d\u4e4b\u6d41",
        "\u53c2\u4e0e3\u6b21\u4efb\u610f\u6a21\u5f0f\u7684\u5947\u6ce2\u5bf9\u51b3",
        "\u5b8c\u62105\u7b14\u5bb6\u56ed\u4ea4\u6613\u7ad9\u8ba2\u5355",
        "\u5f00\u542f10\u4e2a\u91ce\u5916\u968f\u673a\u5b9d\u7bb1", "\u661f\u7ed310\u53ea\u5947\u6ce2",
        "\u5b8c\u62102\u6b21\u5f80\u5384\u6b8b\u5f71\u59d4\u6258",
        "\u5b8c\u62103\u6b21\u5371\u673a\u8ba8\u4f10",
        "\u51fb\u8d25\u6216\u661f\u7ed33\u53ea\u5934\u76ee\u6216\u7279\u5f02\u4f53\u5947\u6ce2",
    }
    assert {r["name"] for r in rows if r["page"] == "daily"} == daily
    assert {r["name"] for r in rows if r["page"] == "weekly"} == weekly


def test_all_observed_production_names_and_report_only_evidence():
    catalog = content.load_catalog()
    assert {r["name"] for r in catalog.records(kind="building")} == {
        "\u5de5\u4f5c\u53f0", "\u5171\u9e23\u77f3\u53f0", "\u70f9\u996a\u9505"}
    assert catalog.records(kind="building_tab")[0]["name"] == "\u8015\u4f5c\u5c0f\u5c4b"
    assert catalog.records(kind="recipe")[0]["name"] == "\u666e\u901a\u5c0f\u4efd\u6ce2\u6ce2\u997c"
    expected = {"\u6d6e\u97f3\u98ce\u94c3\u59d4\u6258", "\u5c18\u77f3\u7816\u4f9b\u5e94",
                "\u6843\u8354\u5b50\u5f81\u96c6", "\u82d7\u9e21\u6728\u96d5\u59d4\u6258",
                "\u65b0\u9c9c\u7684\u86cb\u5f81\u96c6", "\u72fc\u795e\u77f3\u4fd1\u6279\u91cf\u59d4\u6258",
                "\u6708\u9ebb\u5e03\u8ba2\u5355", "\u871c\u6c41\u5f81\u96c6", "\u6591\u7ea2\u83c7\u5f81\u96c6"}
    assert {r["name"] for r in catalog.records(kind="order")} == expected
    for name in ("\u6708\u9ebb\u5e03", "\u72fc\u795e\u77f3\u4fd1"):
        row, = catalog.get_by_name(name)
        assert {s["kind"] for s in row["sources"]} == {"report"}
        assert not row["binding"]["supported"] and not row["game_ids"]


def test_historical_candidates_are_separate_and_opt_in():
    catalog = content.load_catalog()
    rows = catalog.records(include_historical=True)
    historical = [r for r in rows if r["provenance"] == "historical"]
    assert len(rows) == 57 and len(historical) == 10
    assert all(r["profile_id"] is None and r["page"] is None for r in historical)
    name = "\u5c18\u77f3\u7816"
    assert catalog.get_by_name(name, kind="recipe") == []
    row, = catalog.get_by_name(name, kind="recipe", include_historical=True)
    assert row["game_ids"] == {"products": "120001", "common_item": "351000"}
    assert row["sources"][0]["commit"] == "422f7d9a2550f0b83af335edfd0ea7b1d2e2318c"
    assert not row["authorizes_execution"] and not row["binding"]["supported"]
    biscuit = catalog.get_by_name("\u5c0f\u4efd\u6ce2\u6ce2\u997c", include_historical=True)
    assert {r["provenance"] for r in biscuit} == {"observed", "historical"}
    assert next(r for r in biscuit if r["provenance"] == "historical")["game_ids"]["products"] == "910141"
    assert next(r for r in biscuit if r["provenance"] == "observed")["game_ids"] == {}


def test_query_matches_registry_at_query_time_only(data, tmp_path, monkeypatch):
    calls = []
    def forbidden():
        raise AssertionError("loading or descriptive enumeration consulted combat")
    monkeypatch.setattr(content, "_stage_registry", forbidden)
    catalog = content.load_catalog(write_json(tmp_path / "content.json", data))
    catalog.records()
    catalog.get_by_name("missing")
    catalog.get_by_name("\u7ed3\u6676\u8403\u53d6")
    row = data["entries"][0]
    spec = {"stage": row["name"], "difficulty": "II", "mode": "daily_resource",
            "supported": False, "reason": "capture_calibration_required", "cost": 9999,
            "default_enabled": True, "controls": {"attack": [1, 2]}}
    def registry():
        calls.append(True)
        return {row["profile_id"]: spec}
    monkeypatch.setattr(content, "_stage_registry", registry)
    first, = content.get_by_name(row["name"], catalog=catalog)
    assert first["binding"] == {"profile_id": row["profile_id"], "supported": False,
                                "reason": "capture_calibration_required"}
    spec.update(supported=True, reason="calibrated")
    second, = catalog.get_by_name(row["name"])
    assert second["binding"]["supported"] is True and len(calls) == 2
    assert not second["authorizes_execution"]
    assert not {"cost", "controls", "default_enabled"} & second.keys()
    assert not {"cost", "controls", "default_enabled"} & second["binding"].keys()
    assert first["binding"]["supported"] is False


@pytest.mark.parametrize("override,reason", [
    (None, "unknown_profile"), ({"stage": "Wrong"}, "profile_identity_mismatch"),
    ({"difficulty": "I"}, "profile_identity_mismatch"),
    ({"mode": "crisis"}, "profile_identity_mismatch"),
    ({"supported": 1}, "calibrated"),
])
def test_invalid_profile_bindings_fail_closed(override, reason, monkeypatch):
    catalog = content.load_catalog()
    row = catalog.records(kind="stage")[0]
    spec = {"stage": row["name"], "difficulty": "II", "mode": "daily_resource",
            "supported": True, "reason": "calibrated"}
    registry = {} if override is None else {row["profile_id"]: {**spec, **override}}
    monkeypatch.setattr(content, "_stage_registry", lambda: registry)
    result, = catalog.get_by_name(row["name"])
    assert not result["binding"]["supported"]
    assert result["binding"]["reason"] == reason
    assert not result["authorizes_execution"]


def test_real_registry_binding_does_not_promote_unverified_profiles():
    from module.combat import stage_registry
    registry = stage_registry()
    catalog = content.load_catalog()
    for entry in catalog.records(kind="stage"):
        row, = catalog.get_by_name(entry["name"], difficulty=entry["difficulty"])
        assert not row["authorizes_execution"]
        if entry["profile_id"]:
            assert row["binding"]["supported"] == registry[entry["profile_id"]]["supported"]
            assert row["binding"]["reason"] == registry[entry["profile_id"]]["reason"]
        else:
            assert row["binding"]["reason"] == "unbound"


def test_exact_name_normalization_ambiguity_and_detached_results():
    catalog = content.load_catalog()
    rows = catalog.get_by_name(" \u6697\u7130 \u517d ")
    assert {r["difficulty"] for r in rows} == {"I", "II"}
    assert len(catalog.get_by_name("\u6697\u7130\u517d", difficulty="\u2161")) == 1
    assert catalog.get_by_name("\u6697\u7130") == []
    assert catalog.get_by_name("") == []
    assert catalog.get_by_name(" \t ") == []
    herbs, = catalog.get_by_name("\u7ba1\u7ba1\u5947\u6ce2,\u6551\u6551\u8349\u836f")
    assert herbs["profile_id"] == "crisis_herbs_ii"
    rows[0]["sources"][0]["sha256"] = "forged"
    rows[0]["binding"]["supported"] = "forged"
    rows[0]["aliases"].append("forged")
    catalog.sources.clear()
    catalog.records()[0]["source_refs"].clear()
    assert catalog.sources and catalog.records()[0]["source_refs"]
    assert catalog.get_by_name("forged") == []
    assert catalog.get_by_name("\u6697\u7130\u517d")[0]["sources"][0]["sha256"] != "forged"


@pytest.mark.parametrize("field,value", [
    ("schema_version", True), ("schema_version", "1"), ("schema_version", 2),
    ("sources", []), ("sources", {}), ("entries", []), ("entries", {}),
])
def test_malformed_catalog(data, tmp_path, field, value):
    data[field] = value
    with pytest.raises(content.CatalogError):
        content.load_catalog(write_json(tmp_path / "bad.json", data))


@pytest.mark.parametrize("field,value", [
    ("id", "123"), ("id", "historical:fake"), ("kind", []), ("kind", "unknown"),
    ("provenance", "current"), ("name", ""), ("name", []), ("aliases", "alias"),
    ("aliases", [""]), ("aliases", ["X", " x "]), ("page", "unknown"),
    ("page", []), ("tab", []), ("difficulty", None), ("difficulty", True),
    ("source_refs", []), ("source_refs", ["missing"]), ("source_refs", [[]]),
    ("source_refs", ["daily_catalog", "daily_catalog"]),
    ("source_refs", ["historical_products"]), ("source_refs", ["weekly_report"]),
    ("profile_id", "bad:profile"), ("game_ids", {"dungeon": "123"}),
    ("cost", 30), ("supported", True), ("enabled", True), ("controls", {}),
])
def test_malformed_entries_reject_executable_fields(data, tmp_path, field, value):
    data["entries"][0][field] = value
    with pytest.raises(content.CatalogError):
        content.load_catalog(write_json(tmp_path / "bad.json", data))


@pytest.mark.parametrize("field,value", [
    ("sha256", "x" * 64), ("sha256", None), ("manifest_sha256", "a" * 63),
    ("capture", "../escape"), ("capture", "/absolute"),
    ("captured_at_utc", "2026-12-01T10:00:00"), ("captured_at_utc", 1),
    ("client_version", None), ("kind", "unknown"), ("path", "extra"),
])
def test_malformed_capture_source(data, tmp_path, field, value):
    data["sources"]["daily_catalog"][field] = value
    with pytest.raises(content.CatalogError):
        content.load_catalog(write_json(tmp_path / "bad.json", data))


@pytest.mark.parametrize("path", ["/absolute", "../escape", "a/../b", "a\\b", "a//b", "./b", "a:b"])
def test_unsafe_source_paths(data, tmp_path, path):
    data["sources"]["weekly_report"]["path"] = path
    with pytest.raises(content.CatalogError):
        content.load_catalog(write_json(tmp_path / "bad.json", data))


def test_duplicates(data, tmp_path):
    for change in ("id", "identity", "profile"):
        candidate = copy.deepcopy(data["entries"][0])
        if change != "id":
            candidate["id"] = "stage:another:ii"
        if change == "profile":
            candidate["name"] = "Another"
        if change == "identity":
            candidate["profile_id"] = None
        value = {**data, "entries": [*data["entries"], candidate]}
        with pytest.raises(content.CatalogError, match="duplicate"):
            content.load_catalog(write_json(tmp_path / "bad.json", value))


@pytest.mark.parametrize("raw", [
    '{"schema_version":1,"schema_version":1}', '{"sources":{"x":1,"x":2}}',
    '{"schema_version":NaN}', '{"schema_version":Infinity}', '{"schema_version":1.0}',
    '[]', 'null', '{',
])
def test_invalid_json_and_duplicate_object_keys(tmp_path, raw):
    path = tmp_path / "bad.json"
    path.write_text(raw)
    with pytest.raises(content.CatalogError):
        content.load_catalog(path)


@pytest.mark.parametrize("field,value", [
    ("profile_id", "daily_silver_ii"), ("page", "production_cooking"),
    ("tab", "recent"), ("difficulty", "II"), ("game_ids", {"products": 123}),
    ("game_ids", {}), ("source_refs", ["cooking"]),
])
def test_historical_cannot_claim_current_identity_or_execution(data, tmp_path, field, value):
    row = next(r for r in data["entries"] if r["provenance"] == "historical")
    row[field] = value
    with pytest.raises(content.CatalogError):
        content.load_catalog(write_json(tmp_path / "bad.json", data))


@pytest.fixture
def private_fixture(tmp_path, data):
    root = tmp_path / "private"
    original = b"synthetic immutable capture bytes, not game evidence"
    sha = hashlib.sha256(original).hexdigest()
    image = root / "originals" / (sha + ".png")
    image.parent.mkdir(parents=True)
    image.write_bytes(original)
    source = {**data["sources"]["daily_catalog"], "sha256": sha}
    meta = {"schema_version": 1, "name": source["capture"], "sha256": sha,
            "original": "originals/" + sha + ".png", "version_name": source["client_version"],
            "captured_at_utc": source["captured_at_utc"], "package": "com.manjuu.promilia",
            "width": 1280, "height": 720, "rotation_quarters": 0}
    manifest = write_json(root / "captures" / (source["capture"] + ".json"), meta)
    source["manifest_sha256"] = digest(manifest)
    data = {"schema_version": 1, "sources": {"daily_catalog": source}, "entries": [data["entries"][0]]}
    path = write_json(tmp_path / "content.json", data)
    return path, root, image, manifest, data


def test_private_sources_optional_but_explicit_roots_strict(private_fixture, tmp_path):
    path, root, image, manifest, _ = private_fixture
    assert content.load_catalog(path).sources["daily_catalog"]["integrity"] == "not_checked"
    assert content.load_catalog(path, capture_store=root).sources["daily_catalog"]["integrity"] == "verified"
    with pytest.raises(content.CatalogError, match="unavailable"):
        content.load_catalog(path, capture_store=tmp_path / "absent")
    image.unlink()
    content.load_catalog(path)
    with pytest.raises(content.CatalogError, match="unavailable"):
        content.load_catalog(path, capture_store=root)
    manifest.unlink()
    with pytest.raises(content.CatalogError, match="unavailable"):
        content.load_catalog(path, capture_store=root)


@pytest.mark.parametrize("target", ["original", "manifest"])
def test_hash_mismatch_fails_closed(private_fixture, target):
    path, root, image, manifest, _ = private_fixture
    (image if target == "original" else manifest).write_bytes(b"corrupt")
    with pytest.raises(content.CatalogError, match="SHA256 mismatch"):
        content.load_catalog(path, capture_store=root)


def test_manifest_semantics_checked_even_with_matching_hash(private_fixture):
    path, root, _image, manifest, data = private_fixture
    meta = json.loads(manifest.read_text())
    meta["original"] = "../outside.png"
    write_json(manifest, meta)
    data["sources"]["daily_catalog"]["manifest_sha256"] = digest(manifest)
    write_json(path, data)
    with pytest.raises(content.CatalogError, match="manifest does not match"):
        content.load_catalog(path, capture_store=root)


def test_symlink_escape_rejected(private_fixture, tmp_path):
    path, root, image, _, _ = private_fixture
    outside = tmp_path / "outside.png"
    outside.write_bytes(image.read_bytes())
    image.unlink()
    image.symlink_to(outside)
    with pytest.raises(content.CatalogError, match="escapes"):
        content.load_catalog(path, capture_store=root)


def test_report_and_historical_roots_hash_validation(tmp_path, data):
    root = tmp_path / "sources"
    report = write_json(root / "report.json", {"synthetic": True})
    historical = write_json(root / "NewTable/products.json", [{"id": 120001}])
    data["sources"] = {
        "weekly_report": {"kind": "report", "path": "report.json", "sha256": digest(report)},
        "historical_products": {"kind": "historical", "repository": "test/synthetic", "commit": "a" * 40,
                                "files": [{"path": "NewTable/products.json", "sha256": digest(historical)}]},
    }
    data["entries"] = [next(r for r in data["entries"] if r["id"] == "order:moon_cloth"),
                       next(r for r in data["entries"] if r["id"] == "historical:recipe:products:120001")]
    path = write_json(tmp_path / "content.json", data)
    catalog = content.load_catalog(path, report_root=root, historical_root=root)
    assert {s["integrity"] for s in catalog.sources.values()} == {"verified"}
    historical.write_bytes(b"corrupt")
    with pytest.raises(content.CatalogError, match="SHA256 mismatch"):
        content.load_catalog(path, historical_root=root)
    report.write_bytes(b"corrupt")
    with pytest.raises(content.CatalogError, match="SHA256 mismatch"):
        content.load_catalog(path, report_root=root)


def test_loading_does_not_import_combat_or_device():
    result = subprocess.run([sys.executable, "-B", "-c", """
import sys
from module.content_catalog import load_catalog
catalog = load_catalog()
assert catalog.records()
assert 'module.combat' not in sys.modules
assert 'module.device' not in sys.modules
"""], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("kwargs", [{"kind": []}, {"kind": "unknown"}, {"difficulty": []},
                                   {"difficulty": 2}, {"include_historical": 1}])
def test_invalid_query_options(kwargs):
    with pytest.raises(content.CatalogError):
        content.load_catalog().get_by_name("anything", **kwargs)


def test_available_private_capture_hashes():
    data = json.loads(content.CATALOG_PATH.read_text())
    paths = [STORE / "captures" / (s["capture"] + ".json") for s in data["sources"].values()
             if s["kind"] == "capture"]
    if not all(p.is_file() for p in paths):
        pytest.skip("private source manifests unavailable; synthetic integrity tests still run")
    catalog = content.load_catalog(capture_store=STORE)
    assert all(s["integrity"] == "verified" for s in catalog.sources.values() if s["kind"] == "capture")


def test_available_private_report_hashes():
    data = json.loads(content.CATALOG_PATH.read_text())
    if not all((ROOT / "runs" / s["path"]).is_file() for s in data["sources"].values() if s["kind"] == "report"):
        pytest.skip("private report unavailable")
    catalog = content.load_catalog(report_root=ROOT / "runs")
    assert catalog.sources["weekly_report"]["integrity"] == "verified"


def test_available_historical_reference_hashes():
    data = json.loads(content.CATALOG_PATH.read_text())
    paths = [HISTORICAL / f["path"] for s in data["sources"].values() if s["kind"] == "historical"
             for f in s["files"]]
    if not all(p.is_file() for p in paths):
        pytest.skip("historical reference checkout unavailable")
    catalog = content.load_catalog(historical_root=HISTORICAL)
    assert catalog.sources["historical_products"]["integrity"] == "verified"
