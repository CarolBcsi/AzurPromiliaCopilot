"""Validate and inspect a private projection in place; no copying or device I/O.

Example: python tools/import_metadata.py /private/export --expected-client-version 1.0 \
    --expected-resource-versions '{"default_package":"123"}' --search 'Stage II'

add_arguments/inspect_catalog can also back APC's read-only metadata subcommand.
"""

import argparse
import json
import sys
from pathlib import Path


def add_arguments(parser):
    parser.add_argument("export_dir", type=Path)
    parser.add_argument("--expected-client-version")
    parser.add_argument("--expected-resource-versions", type=json.loads,
                        help="complete JSON object mapping package names to version strings")
    parser.add_argument("--allow-historical", action="store_true", help="offline historical preview only")
    parser.add_argument("--dataset", choices=("items", "stages", "rewards", "icons"))
    query = parser.add_mutually_exclusive_group()
    query.add_argument("--id", dest="record_id")
    query.add_argument("--search")
    parser.add_argument("--exact", action="store_true", help="disable search-term normalization")
    parser.add_argument("--limit", type=int, default=50)


def inspect_catalog(args):
    from module.metadata import MetadataCatalog, MetadataError

    if args.limit < 1:
        raise MetadataError("--limit must be positive")
    if args.record_id is not None and args.dataset is None:
        raise MetadataError("--id requires --dataset")
    catalog = MetadataCatalog.load(args.export_dir, args.expected_client_version,
                                   args.expected_resource_versions, allow_historical=args.allow_historical)
    result = {"ok": True, **catalog.summary()}
    if args.record_id is not None:
        record = catalog.get(args.dataset, args.record_id)
        rows = [] if record is None else [record]
    elif args.search is not None:
        rows = catalog.search(args.search, args.dataset, normalized=not args.exact)
    elif args.dataset is not None:
        rows = catalog.records(args.dataset)
    else:
        return result
    result.update(records=rows[:args.limit], total=len(rows), truncated=len(rows) > args.limit)
    return result


def main(argv=None):
    from module.metadata import MetadataError

    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    args = parser.parse_args(argv)
    try:
        result = inspect_catalog(args)
    except MetadataError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.exit(main())
