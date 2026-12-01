"""Read-only APC projection catalog, independent of the extractor and ADB.

Schema 1 uses manifest.json with source {kind, client_version,
resource_versions, commit} and a files mapping whose values contain path,
sha256, size_bytes. Dataset identity comes from the relative path, not the
mapping key: items.json, stages.json, rewards.json, icons.json, issues.json,
and text/zh-CN.json. All are arrays of objects except the text dictionary.
Projection records use a unique namespaced key and a possibly shared string id.
Text values may be strings or source-bearing records with a string value.

Checksums establish consistency with the supplied manifest, not authenticity.
Only descriptive fields enter lookups. A version match never authorizes combat
or supplies a calibrated cost. Keep exports in a private, ignored directory;
this module never copies, writes, downloads, or opens raw client resources.
"""

import copy
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path, PurePosixPath

DATASETS = ("items", "stages", "rewards", "icons")
_PATHS = {name + ".json" for name in (*DATASETS, "issues")} | {"text/zh-CN.json"}
_FIELDS = ("key", "id", "name", "name_id", "name_ref", "names", "icon_ref", "difficulty",
           "keywords", "aliases", "reference", "reference_kind", "safe_relative_path")


class MetadataError(ValueError):
    """The complete projection cannot be safely used; no partial catalog."""


def _require(condition, message):
    if not condition:
        raise MetadataError(message)


def _string(value):
    return isinstance(value, str) and bool(value.strip())


def normalize_term(value):
    """NFKC, casefold, and whitespace removal only; no fuzzy/substring match."""
    _require(isinstance(value, str), "search term must be a string")
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate JSON object key")
        result[key] = value
    return result


def _constant(value):
    raise MetadataError("non-finite JSON number")


def _float(value):
    result = float(value)
    _require(math.isfinite(result), "non-finite JSON number")
    return result


def _json(data, label):
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                          parse_constant=_constant, parse_float=_float)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise MetadataError(f"invalid JSON in {label}: {exc}") from exc


def _path(root, relative):
    _require(_string(relative) and "\\" not in relative and ":" not in relative
             and "\0" not in relative, "invalid relative file path")
    path = PurePosixPath(relative)
    _require(not path.is_absolute() and path.parts
             and all(part not in (".", "..") for part in path.parts)
             and path.as_posix() == relative, "invalid relative file path")
    try:
        resolved = (root / relative).resolve(strict=True)
        _require(resolved.is_relative_to(root), "file path escapes export directory")
        _require(resolved.is_file(), "listed path must be a regular file")
    except (OSError, RuntimeError) as exc:
        raise MetadataError(f"cannot read listed path: {relative}") from exc
    return resolved


def _versions(value, label):
    _require(isinstance(value, dict)
             and all(_string(k) and _string(v) for k, v in value.items()),
             label + " must map resource names to version strings")


def _validate_source(source, expected_client, expected_resources, allow_historical):
    _require(isinstance(source, dict), "manifest source must be an object")
    _require(source.get("kind") in ("local_client", "historical_dump"), "unknown source kind")
    _require({"client_version", "resource_versions", "commit"} <= source.keys(),
             "source requires client_version, resource_versions, and commit")
    _require(source["commit"] is None or _string(source["commit"]),
             "source commit must be a string or null")
    client, resources = source["client_version"], source["resource_versions"]
    _require(client is None or _string(client), "source client_version must be a string or null")
    _versions(resources, "source resource_versions")
    historical = source["kind"] == "historical_dump"
    _require(not historical or allow_historical,
             "historical_dump is offline preview only; pass allow_historical=True")
    if not historical:
        _require(_string(client) and bool(resources), "local_client requires complete version provenance")
        _require(_string(expected_client) and isinstance(expected_resources, dict)
                 and bool(expected_resources), "explicit expected client and resource versions are required")
    if expected_client is not None:
        _require(_string(expected_client), "expected_client_version must be a nonempty string")
        _require(client == expected_client, "client version mismatch")
    if expected_resources is not None:
        _versions(expected_resources, "expected_resource_versions")
        _require(resources == expected_resources, "resource version mismatch")
    return not historical


def _record_source(row, source):
    if "source" in row:
        provenance = row["source"]
        _require(isinstance(provenance, dict)
                 and all(provenance.get(k) == source[k]
                         for k in ("kind", "client_version", "resource_versions", "commit")),
                 "record source differs from manifest source")


def _text_values(value, source):
    _require(isinstance(value, dict), "text/zh-CN.json must be a dictionary")
    result = {}
    for key, row in value.items():
        _require(_string(key), "text keys must be nonempty strings")
        if isinstance(row, dict):
            _require(_string(row.get("id")), "text record IDs must be nonempty strings")
            _require(row.get("key", key) == key, "text record key differs from dictionary key")
            _require(row.get("locale", "zh-CN") == "zh-CN", "text locale must be zh-CN")
            _record_source(row, source)
            row = row.get("value")
        _require(isinstance(row, str), "text values must be strings or records with a string value")
        result[key] = row
    return result


def _records(value, dataset, text, source):
    _require(isinstance(value, list), dataset + " must be an array")
    result = {}
    for row in value:
        _require(isinstance(row, dict), dataset + " records must be objects")
        record_id = row.get("id")
        _require(_string(record_id), dataset + " record IDs must be nonempty strings")
        key = row.get("key", record_id)
        _require(_string(key), dataset + " record keys must be nonempty strings")
        _require(key not in result, dataset + " contains duplicate record keys/IDs")
        _record_source(row, source)
        _require(row.get("name") is None or isinstance(row["name"], str),
                 dataset + ".name must be a string or null")
        for field in ("name_id", "name_ref", "icon_ref", "reference", "reference_kind"):
            _require(row.get(field) is None or _string(row[field]),
                     dataset + "." + field + " must be a nonempty string or null")
        if "names" in row:
            _require(isinstance(row["names"], dict)
                     and all(_string(k) and isinstance(v, str) for k, v in row["names"].items()),
                     dataset + ".names must map locales to strings")
        if "safe_relative_path" in row:
            _require(type(row["safe_relative_path"]) is bool, "safe_relative_path must be bool")
        difficulty = row.get("difficulty")
        _require(difficulty is None or _string(difficulty) or type(difficulty) is int,
                 dataset + ".difficulty must be a label, integer, or null")
        for field in ("keywords", "aliases"):
            if field in row:
                _require(isinstance(row[field], list) and all(_string(t) for t in row[field]),
                         dataset + "." + field + " must be an array of nonempty strings")
        # Never pass profile fields (supported, enabled, cost, controls, etc.) through.
        record = {key: copy.deepcopy(row[key]) for key in _FIELDS if key in row}
        name_ref = record.get("name_ref") or record.get("name_id")
        if record.get("name") is None and name_ref in text:
            record["name"] = text[name_ref]
        result[key] = record
    return result


class MetadataCatalog:
    """Validated descriptive metadata. Returned mappings are detached copies."""

    def __init__(self, source, datasets, text, issues, runtime_compatible):
        self._source = copy.deepcopy(source)
        self._datasets = copy.deepcopy(datasets)
        self._text = copy.deepcopy(text)
        self._issues = copy.deepcopy(issues)
        self._runtime_compatible = runtime_compatible
        self._exact, self._normalized = {}, {}
        for dataset, records in self._datasets.items():
            for key, record in records.items():
                terms = [key, record["id"], record.get("name"), *record.get("keywords", []),
                         *record.get("aliases", [])]
                for term in terms:
                    if not term:
                        continue
                    for index, search_key in ((self._exact, term), (self._normalized, normalize_term(term))):
                        hits = index.setdefault(search_key, [])
                        ref = (dataset, key)
                        if ref not in hits:
                            hits.append(ref)

    @classmethod
    def load(cls, export_dir, expected_client_version, expected_resource_versions, *, allow_historical=False):
        """Load atomically after validating every listed file and all six datasets.

        Local-client catalogs require exact, complete caller-supplied versions.
        Historical catalogs require explicit opt-in and remain preview-only even
        when versions match. Only a historical preview may omit expectations
        with None; supplied expectations are always checked.
        """
        _require(type(allow_historical) is bool, "allow_historical must be bool")
        try:
            root = Path(export_dir).resolve(strict=True)
            _require(root.is_dir(), "export_dir must be a directory")
            manifest_path = _path(root, "manifest.json")
            manifest = _json(manifest_path.read_bytes(), "manifest.json")
            _require(isinstance(manifest, dict), "manifest must be an object")
            _require(type(manifest.get("schema_version")) is int and manifest["schema_version"] == 1,
                     "unsupported manifest schema_version")
            compatible = _validate_source(manifest.get("source"), expected_client_version,
                                          expected_resource_versions, allow_historical)
            files = manifest.get("files")
            _require(isinstance(files, dict) and files, "manifest files must be a nonempty mapping")
            payloads, seen_paths = {}, set()
            for entry in files.values():
                _require(isinstance(entry, dict), "manifest file entry must be an object")
                relative = entry.get("path")
                path = _path(root, relative)
                _require(path not in seen_paths and path != manifest_path,
                         "duplicate or self-referential manifest file path")
                seen_paths.add(path)
                digest, size = entry.get("sha256"), entry.get("size_bytes")
                _require(isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest),
                         "file sha256 must be a 64-digit hex string")
                _require(type(size) is int and size >= 0, "file size_bytes must be a nonnegative integer")
                _require(path.stat().st_size == size, f"file size mismatch: {relative}")
                hasher, chunks, actual_size = hashlib.sha256(), [], 0
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(chunk)
                        actual_size += len(chunk)
                        if relative in _PATHS:
                            chunks.append(chunk)
                _require(actual_size == size, f"file size mismatch: {relative}")
                _require(hasher.hexdigest() == digest.lower(), f"file SHA256 mismatch: {relative}")
                if relative in _PATHS:
                    payloads[relative] = _json(b"".join(chunks), relative)
            _require(_PATHS <= payloads.keys(), "manifest is missing required dataset files")
        except (OSError, RuntimeError) as exc:
            raise MetadataError("cannot read metadata export") from exc
        text = _text_values(payloads["text/zh-CN.json"], manifest["source"])
        issues = payloads["issues.json"]
        _require(isinstance(issues, list) and all(isinstance(issue, dict) for issue in issues),
                 "issues.json must be an array of objects")
        _require(all("id" not in issue or _string(issue["id"]) for issue in issues),
                 "issue record IDs must be nonempty strings")
        for issue in issues:
            _record_source(issue, manifest["source"])
        datasets = {name: _records(payloads[name + ".json"], name, text, manifest["source"])
                    for name in DATASETS}
        return cls(manifest["source"], datasets, text, issues, compatible)

    @property
    def source(self):
        return copy.deepcopy(self._source)

    @property
    def text(self):
        return copy.deepcopy(self._text)

    @property
    def issues(self):
        return copy.deepcopy(self._issues)

    @property
    def runtime_compatible(self):
        """Version-compatible descriptive lookup, NOT combat authorization."""
        return self._runtime_compatible

    def require_runtime(self):
        _require(self.runtime_compatible, "historical metadata is offline preview only")

    def _dataset(self, dataset):
        _require(isinstance(dataset, str) and dataset in self._datasets, "unknown metadata dataset")
        return self._datasets[dataset]

    def records(self, dataset):
        return copy.deepcopy(list(self._dataset(dataset).values()))

    def get(self, dataset, record_id):
        """Exact key or unique source ID; ambiguous bare IDs raise MetadataError."""
        _require(_string(record_id), "record ID must be a nonempty string")
        records = self._dataset(dataset)
        if record_id in records and "key" in records[record_id]:
            return copy.deepcopy(records[record_id])
        matches = [row for row in records.values() if row["id"] == record_id]
        _require(len(matches) <= 1, "ambiguous record ID; use a namespaced key")
        return copy.deepcopy(matches[0]) if matches else None

    @property
    def keyword_registry(self):
        """Normalized terms to ALL candidate identities, retaining ambiguity."""
        return {term: [{"dataset": dataset,
                        **{field: self._datasets[dataset][key][field] for field in ("key", "id")
                           if field in self._datasets[dataset][key]}}
                       for dataset, key in refs] for term, refs in self._normalized.items()}

    def search(self, term, dataset=None, *, normalized=True):
        """Return all exact/normalized candidates, never a selected authorization."""
        _require(isinstance(term, str), "search term must be a string")
        _require(type(normalized) is bool, "normalized must be bool")
        if dataset is not None:
            self._dataset(dataset)
        index, key = (self._normalized, normalize_term(term)) if normalized else (self._exact, term)
        return [{"dataset": name, **copy.deepcopy(self._datasets[name][record_id])}
                for name, record_id in index.get(key, []) if dataset is None or name == dataset]

    def summary(self):
        return {"schema_version": 1, "source": self.source,
                "runtime_compatible": self.runtime_compatible, "authorizes_combat": False,
                "counts": {name: len(records) for name, records in self._datasets.items()},
                "text_count": len(self._text), "issue_count": len(self._issues)}
