"""Append only measured account resource values for the local dashboard."""
import fcntl
import json
import math
import os
from datetime import UTC, datetime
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
        if page == "home_food" and item.get("inventory_verified") is True:
            food = item.get("food")
            if isinstance(food, (list, tuple)) and len(food) == 2:
                values["food"] = food[0]
            for stock in item.get("items", []):
                if isinstance(stock, dict) and stock.get("key") == "bread" and stock.get("verified") is True:
                    values["biscuits"] = stock.get("owned")
        if page == "production_cooking" and item.get("recipe_verified") is True:
            values["biscuits"] = item.get("owned_product")
            for material in item.get("materials", []):
                if isinstance(material, dict) and material.get("key") == "biscuit_material":
                    values["wheat"] = material.get("owned")
        if (page == "farm_seeds" and item.get("destination_verified") is True
                and item.get("icon_verified") is True and item.get("seed") == "wheat"):
            values["wheat_seeds"] = item.get("owned")
        if page == "home_orders" and not item.get("issues"):
            values["coins"] = item.get("coins")
        resource = item.get("resource") or {}
        if isinstance(resource, dict) and resource.get("verified") is True:
            key = {"crisis_gold_ticket": "gold_tickets", "stamina": "stamina"}.get(resource.get("kind"))
            if key:
                values[key] = resource.get("current")
        limits = item.get("limits") or {}
        weekly = limits.get("weekly_claims") if isinstance(limits, dict) else None
        if isinstance(weekly, dict) and weekly.get("verified") is True:
            values["weekly_claims"] = weekly.get("remaining")
        if page in ("battle_pass_tasks", "battle_pass_rewards"):
            values["battlepass_level"] = item.get("level")
            xp = item.get("xp")
            if isinstance(xp, (list, tuple)) and len(xp) == 2:
                values.update(battlepass_exp=xp[0], battlepass_exp_total=xp[1])
        for key in ("report", "daily", "weekly", "maintenance", "orders", "evidence", "states", "observation", "after"):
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
    row = {"time": datetime.now(UTC).isoformat(), "serial": serial,
           "kind": kind, "values": observed}
    path = ROOT / "runs" / "metrics.jsonl"
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as output:
        fcntl.flock(output, fcntl.LOCK_EX)
        output.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        output.flush()
        os.fsync(output.fileno())
