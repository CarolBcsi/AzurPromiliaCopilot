"""Descriptive, provenance-backed content; never an execution allowlist.

Loading uses only the standard library and does not discover private paths.
Explicit source roots request strict integrity checks; omitted roots leave the
corresponding sources unchecked. Hashes establish consistency, not authenticity.
Combat is imported only when a query resolves a nonempty profile reference.
"""

import copy
import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path, PurePosixPath

CATALOG_PATH = Path(__file__).resolve().parents[1] / "assets/catalogs/content.json"
KINDS = frozenset({"stage", "building", "building_tab", "recipe", "order", "activity"})
_PAGES = {"stage": {"daily_catalog", "crisis_catalog", "weekly_catalog"},
          "building": {"production_buildings"}, "building_tab": {"production_buildings"},
          "recipe": {"production_cooking"}, "order": {"home_orders"},
          "activity": {"daily", "weekly"}}
_MODES = {"daily_catalog": "daily_resource", "crisis_catalog": "crisis",
          "weekly_catalog": "weekly_remnant"}
_DIFFICULTIES = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}
_ENTRY_FIELDS = {"id", "kind", "provenance", "name", "aliases", "page", "tab",
                 "difficulty", "source_refs", "profile_id", "game_ids"}
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_TOKEN = re.compile(r"[a-z][a-z0-9_]*\Z")
_ID = re.compile(r"[a-z][a-z0-9_]*(?::[a-z0-9_]+)+\Z")


class CatalogError(ValueError):
    """Invalid catalog or explicitly requested source verification failure."""


def _require(condition, message):
    if not condition:
        raise CatalogError(message)


def _string(value):
    return isinstance(value, str) and bool(value.strip()) and not any(ord(c) < 32 for c in value)


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _normalize(value):
    _require(isinstance(value, str), "name must be a string")
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate JSON object key")
        result[key] = value
    return result


def _no_number(value):
    raise CatalogError("non-integer JSON number")


def _read_json(path):
    try:
        _require(path.is_file() and path.stat().st_size <= 2 * 1024 * 1024,
                 "JSON source must be a regular file of at most 2 MiB")
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object,
                          parse_constant=_no_number, parse_float=_no_number)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise CatalogError(f"cannot load JSON {path}: {exc}") from exc


def _relative(value):
    _require(_string(value) and "\\" not in value and ":" not in value,
             "invalid relative source path")
    path = PurePosixPath(value)
    _require(not path.is_absolute() and path.parts and path.as_posix() == value
             and not {".", ".."}.intersection(path.parts), "invalid relative source path")
    return value


def _source_path(root, relative):
    try:
        root = Path(root).resolve(strict=True)
        path = (root / _relative(relative)).resolve(strict=True)
        _require(root.is_dir() and path.is_relative_to(root) and path.is_file(),
                 "source path escapes root or is not a regular file")
        return path
    except (OSError, RuntimeError) as exc:
        raise CatalogError(f"source unavailable: {relative}") from exc


def _verify_hash(path, expected):
    try:
        _require(path.stat().st_size <= 32 * 1024 * 1024, "source exceeds 32 MiB")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(65536), b""):
                digest.update(block)
        _require(digest.hexdigest() == expected, f"source SHA256 mismatch: {path.name}")
    except OSError as exc:
        raise CatalogError(f"cannot read source: {path.name}") from exc


def _validate_source(source):
    _require(isinstance(source, dict), "source must be an object")
    kind = source.get("kind")
    if kind == "capture":
        _require(set(source) == {"kind", "capture", "sha256", "manifest_sha256",
                                 "client_version", "captured_at_utc"}, "invalid capture source fields")
        _require(_matches(_TOKEN, source["capture"]), "invalid capture name")
        _require(_string(source["client_version"]), "invalid capture version")
        try:
            stamp = datetime.fromisoformat(source["captured_at_utc"])
            _require(stamp.utcoffset() is not None and stamp.utcoffset().total_seconds() == 0,
                     "capture timestamp must be UTC")
        except (ValueError, TypeError) as exc:
            raise CatalogError("invalid capture timestamp") from exc
        hashes = [source["sha256"], source["manifest_sha256"]]
    elif kind == "report":
        _require(set(source) == {"kind", "path", "sha256"}, "invalid report source fields")
        _relative(source["path"])
        hashes = [source["sha256"]]
    elif kind == "historical":
        _require(set(source) == {"kind", "repository", "commit", "files"},
                 "invalid historical source fields")
        _require(_string(source["repository"]) and isinstance(source["commit"], str)
                 and re.fullmatch(r"[0-9a-f]{40}", source["commit"]), "invalid historical revision")
        _require(isinstance(source["files"], list) and source["files"], "historical files required")
        paths, hashes = set(), []
        for item in source["files"]:
            _require(isinstance(item, dict) and set(item) == {"path", "sha256"},
                     "invalid historical file")
            path = _relative(item["path"])
            _require(path not in paths, "duplicate historical source path")
            paths.add(path)
            hashes.append(item["sha256"])
    else:
        raise CatalogError("unknown source kind")
    _require(all(_matches(_SHA, digest) for digest in hashes), "invalid source SHA256")


def _verify_source(source, root):
    if source["kind"] == "capture":
        path = _source_path(root, "captures/" + source["capture"] + ".json")
        _verify_hash(path, source["manifest_sha256"])
        manifest = _read_json(path)
        original = "originals/" + source["sha256"] + ".png"
        expected = {"name": source["capture"], "sha256": source["sha256"], "original": original,
                    "version_name": source["client_version"], "captured_at_utc": source["captured_at_utc"],
                    "package": "com.manjuu.promilia", "width": 1280, "height": 720,
                    "rotation_quarters": 0, "schema_version": 1}
        _require(isinstance(manifest, dict) and all(manifest.get(k) == v for k, v in expected.items()),
                 "capture manifest does not match catalog")
        _verify_hash(_source_path(root, original), source["sha256"])
    else:
        files = source["files"] if source["kind"] == "historical" else [source]
        for item in files:
            _verify_hash(_source_path(root, item["path"]), item["sha256"])


def _validate_entry(row, sources):
    _require(isinstance(row, dict) and set(row) == _ENTRY_FIELDS, "invalid entry fields")
    _require(_matches(_ID, row["id"]), "invalid stable entry id")
    _require(isinstance(row["kind"], str) and row["kind"] in KINDS, "unknown entry kind")
    _require(row["provenance"] in ("observed", "historical"), "unknown provenance")
    _require(_string(row["name"]), "entry name required")
    _require(isinstance(row["aliases"], list) and all(_string(s) for s in row["aliases"]),
             "aliases must be nonempty strings")
    terms = [_normalize(s) for s in [row["name"], *row["aliases"]]]
    _require(len(terms) == len(set(terms)), "duplicate name or alias")
    refs = row["source_refs"]
    _require(isinstance(refs, list) and refs and all(isinstance(s, str) and s in sources for s in refs),
             "entry needs known source references")
    _require(len(refs) == len(set(refs)), "duplicate source reference")
    _require(isinstance(row["game_ids"], dict), "game_ids must be an object")
    _require(row["profile_id"] is None or _matches(_TOKEN, row["profile_id"]), "invalid profile reference")
    if row["provenance"] == "historical":
        _require(row["id"].startswith("historical:") and row["profile_id"] is None
                 and all(row[k] is None for k in ("page", "tab", "difficulty")),
                 "historical records cannot claim live UI or bind profiles")
        _require(all(sources[s]["kind"] == "historical" for s in refs), "mixed historical provenance")
        _require(row["game_ids"] and all(_matches(_TOKEN, k) and isinstance(v, str)
                 and re.fullmatch(r"[0-9]+", v) for k, v in row["game_ids"].items()),
                 "historical game IDs must be table-keyed numeric strings")
    else:
        _require(not row["id"].startswith("historical:") and not row["game_ids"],
                 "observations cannot assert current game IDs")
        _require(isinstance(row["page"], str) and row["page"] in _PAGES[row["kind"]],
                 "invalid observed page")
        _require(row["tab"] is None or _string(row["tab"]), "invalid observed tab")
        source_kinds = {sources[s]["kind"] for s in refs}
        _require(source_kinds <= {"capture", "report"}, "mixed observed provenance")
        if row["kind"] in {"stage", "building", "building_tab", "recipe"}:
            _require("capture" in source_kinds, "observed catalog entry requires capture evidence")
        if row["kind"] == "stage":
            _require(isinstance(row["difficulty"], str) and row["difficulty"] in _DIFFICULTIES,
                     "stage requires observed difficulty")
        else:
            _require(row["difficulty"] is None and row["profile_id"] is None,
                     "only stages have difficulty and combat profile bindings")


def _stage_registry():
    from module.combat import stage_registry
    return stage_registry()


class ContentCatalog:
    """Use load_catalog(); queries return detached records and preserve ambiguity."""

    def __init__(self, data, verification):
        self._data = copy.deepcopy(data)
        self._verification = dict(verification)

    @property
    def sources(self):
        return {key: {**copy.deepcopy(value), "integrity": self._verification[key]}
                for key, value in self._data["sources"].items()}

    def records(self, *, kind=None, include_historical=False):
        """Descriptors only: no registry import or executable capability snapshot."""
        _require(kind is None or isinstance(kind, str) and kind in KINDS, "unknown query kind")
        _require(type(include_historical) is bool, "include_historical must be bool")
        return [copy.deepcopy(row) for row in self._data["entries"]
                if (kind is None or row["kind"] == kind)
                and (include_historical or row["provenance"] == "observed")]

    def get_by_name(self, name, *, kind=None, difficulty=None, include_historical=False):
        """Exact NFKC/case/whitespace-normalized name or alias; returns all matches.

        A binding reports current registry support, never permission to execute.
        Missing/mismatched bindings fail closed. No cost, control or enable flag
        is copied from the registry. Historical candidates are opt-in.
        """
        term = _normalize(name)
        _require(difficulty is None or isinstance(difficulty, str)
                 and unicodedata.normalize("NFKC", difficulty).upper() in _DIFFICULTIES,
                 "invalid query difficulty")
        diff = unicodedata.normalize("NFKC", difficulty).upper() if difficulty is not None else None
        rows = [row for row in self.records(kind=kind, include_historical=include_historical)
                if term in {_normalize(s) for s in [row["name"], *row["aliases"]]}
                and (diff is None or row["difficulty"] == diff)]
        registry = _stage_registry() if any(row["profile_id"] for row in rows) else {}
        _require(isinstance(registry, dict), "stage registry must be an object")
        sources = self.sources
        for row in rows:
            profile_id = row["profile_id"]
            binding = {"profile_id": profile_id, "supported": False, "reason": "unbound"}
            if profile_id:
                spec = registry.get(profile_id)
                binding["reason"] = "unknown_profile"
                if isinstance(spec, dict):
                    matches = (isinstance(spec.get("stage"), str)
                               and _normalize(spec["stage"]) == _normalize(row["name"])
                               and spec.get("difficulty") == row["difficulty"]
                               and spec.get("mode") == _MODES[row["page"]])
                    binding["reason"] = "profile_identity_mismatch"
                    if matches:
                        binding.update(supported=spec.get("supported") is True,
                                       reason=spec.get("reason", "registry_reason_unavailable"))
            row.update(binding=binding, authorizes_execution=False,
                       sources=[copy.deepcopy(sources[key]) for key in row["source_refs"]])
        return rows


def load_catalog(path=CATALOG_PATH, *, capture_store=None, report_root=None, historical_root=None):
    """Validate the entire catalog atomically, optionally verifying private files.

    Passing a root verifies EVERY source of that kind and fails on missing files,
    escaped paths or hash mismatch. No root means no filesystem lookup for that
    kind, not 'verified'. Schema 1 deliberately has no current game IDs or costs.
    """
    data = _read_json(Path(path))
    _require(isinstance(data, dict) and set(data) == {"schema_version", "sources", "entries"},
             "invalid catalog fields")
    _require(type(data["schema_version"]) is int and data["schema_version"] == 1,
             "unsupported schema_version")
    sources = data["sources"]
    _require(isinstance(sources, dict) and sources, "sources must be a nonempty object")
    for key, source in sources.items():
        _require(_matches(_TOKEN, key), "invalid source id")
        _validate_source(source)
    _require(isinstance(data["entries"], list) and data["entries"], "entries must be a nonempty array")
    ids, identities, bindings = set(), set(), set()
    for row in data["entries"]:
        _validate_entry(row, sources)
        identity = (row["provenance"], row["kind"], _normalize(row["name"]), row["page"],
                    row["tab"], row["difficulty"])
        _require(row["id"] not in ids and identity not in identities, "duplicate entry id or identity")
        _require(row["profile_id"] is None or row["profile_id"] not in bindings, "duplicate profile binding")
        ids.add(row["id"])
        identities.add(identity)
        if row["profile_id"]:
            bindings.add(row["profile_id"])
    roots = {"capture": capture_store, "report": report_root, "historical": historical_root}
    verification = {}
    for key, source in sources.items():
        root = roots[source["kind"]]
        if root is not None:
            _verify_source(source, root)
        verification[key] = "verified" if root is not None else "not_checked"
    return ContentCatalog(data, verification)


def get_by_name(name, *, catalog=None, kind=None, difficulty=None, include_historical=False):
    """Convenience query; pass a loaded catalog to reuse parsing/verification."""
    if catalog is None:
        catalog = load_catalog()
    _require(isinstance(catalog, ContentCatalog), "catalog must be a ContentCatalog")
    return catalog.get_by_name(name, kind=kind, difficulty=difficulty,
                               include_historical=include_historical)
