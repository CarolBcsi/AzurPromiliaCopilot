"""Observe an already-running scheduler through loopback GET /api/status only.

Writes samples.ndjson and report.json in a NEW directory under ignored runs/.
Exit: 0 accepted soak, 1 observed failure, 2 incomplete/invalid, 130 interrupted.
No implicit resume: every invocation must earn its own continuous >=24h evidence.
"""

import argparse
import json
from pathlib import Path
import signal
import sys


def main(argv=None):
    from module.soak import MIN_SECONDS, ROOT, Options, run_observer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True, help="expected dashboard serial, 127.0.0.1:<port>")
    parser.add_argument("--url", default="http://127.0.0.1:22467/api/status", help="loopback HTTP status URL")
    parser.add_argument("--duration", type=float, default=MIN_SECONDS, help="seconds; acceptance requires >=86400")
    parser.add_argument("--interval", type=float, default=30, help="poll seconds, >0 and <=60 (default: 30)")
    parser.add_argument("--timeout", type=float, default=5, help="HTTP timeout seconds, <=interval (default: 5)")
    parser.add_argument("--output", type=Path, help="new output directory below ROOT/runs (default: runs/soak/<id>)")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root for read-only ledger/report evidence")
    args = parser.parse_args(argv)
    options = Options(**vars(args))
    try:
        options.validate()
    except ValueError as exc:
        parser.error(str(exc))

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    handlers = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        output, report = run_observer(options)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "incomplete", "error": type(exc).__name__}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
    print(json.dumps({"status": report["status"], "report": str(output / "report.json"),
                      "samples": str(output / "samples.ndjson")}))
    if report["termination"] == "interrupted":
        return 130
    return {"accepted": 0, "failed": 1, "incomplete": 2}[report["status"]]


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.exit(main())
