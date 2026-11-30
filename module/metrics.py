"""Append only measured account resource values for the local dashboard."""
import fcntl
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def observed_values(report):
    """Extract numeric observations, including partial runs, never inferred balances."""
    values = {}

    def visit(item):
        if isinstance(item, list):
            for child in item:
                visit(child)
            return
        if not isinstance(item, dict):
            return
        page = item.get("page", item.get("kind"))
        points = item.get("points") or {}
        if page in ("daily", "weekly") and isinstance(points, dict) and points.get("verified") is True:
            values[page + "_points"] = points.get("current")
        if page == "home_hub":
            food = item.get("food")
            if isinstance(food, (list, tuple)) and len(food) == 2:
                values["food"] = food[0]
        if page == "home_orders" and not item.get("issues"):
            values["coins"] = item.get("coins")
        resource = item.get("resource") or {}
        if isinstance(resource, dict) and resource.get("verified") is True:
            key = {"crisis_gold_ticket": "gold_tickets", "stamina": "stamina"}.get(resource.get("kind"))
            if key:
                values[key] = resource.get("current")
        if page in ("battle_pass_tasks", "battle_pass_rewards"):
            values["battlepass_level"] = item.get("level")
            xp = item.get("xp")
            if isinstance(xp, (list, tuple)) and len(xp) == 2:
                values.update(battlepass_exp=xp[0], battlepass_exp_total=xp[1])
        for key in ("report", "daily", "weekly", "maintenance", "orders", "evidence", "states", "after"):
            if key in item:
                visit(item[key])

    visit(report)
    return {k: v for k, v in values.items()
            if type(v) in (int, float) and math.isfinite(v) and v >= 0}


def record_metrics(serial, kind, values):
    observed = {k: v for k, v in values.items()
                if isinstance(k, str) and type(v) in (int, float) and math.isfinite(v) and v >= 0}
    if not observed:
        return
    row = {"time": datetime.now(timezone.utc).isoformat(), "serial": serial,
           "kind": kind, "values": observed}
    path = ROOT / "runs" / "metrics.jsonl"
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as output:
        fcntl.flock(output, fcntl.LOCK_EX)
        output.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        output.flush()
        os.fsync(output.fileno())
