import json

from module import metrics


def test_observed_values_extracts_only_positive_observations():
    report = {"daily": {"kind": "daily", "points": {"current": 80, "verified": True}},
              "weekly": {"kind": "weekly", "points": {"current": 100, "verified": False}},
              "maintenance": {"evidence": {"states": [
                  {"page": "home_hub", "food": [25, 12100]},
                  {"page": "home_orders", "coins": 32290, "issues": []},
                  {"page": "home_orders", "coins": 99999, "issues": ["unreadable"]},
                  {"page": "battle_pass_rewards", "level": 21, "xp": [350, 1000]},
                  {"resource": {"kind": "crisis_gold_ticket", "current": 8, "verified": False}},
                  {"resource": {"kind": "crisis_gold_ticket", "current": 7, "verified": True}},
              ]}}}
    assert metrics.observed_values(report) == {
        "daily_points": 80, "food": 25, "coins": 32290, "gold_tickets": 7,
        "battlepass_level": 21, "battlepass_exp": 350, "battlepass_exp_total": 1000}


def test_zero_is_valid_but_negative_bool_and_nonfinite_are_not(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics, "ROOT", tmp_path)
    metrics.record_metrics("offline", "test", {"zero": 0, "negative": -1, "bool": True,
                                               "nan": float("nan"), "unknown": None})
    row = json.loads((tmp_path / "runs/metrics.jsonl").read_text())
    assert row["values"] == {"zero": 0}


def test_after_observation_replaces_before_without_inventing_missing_data():
    report = {"states": [{"page": "home_hub", "food": [25, 100]}],
              "after": {"page": "home_hub", "food": [50, 100]}}
    assert metrics.observed_values(report) == {"food": 50}
    assert metrics.observed_values({"ok": True, "completed": True}) == {}


def test_home_materials_require_identity_and_keep_last_observation():
    report = {"evidence": {"states": [
        {"page": "home_food", "inventory_verified": True, "food": [150, 12400],
         "items": [{"key": "bread", "verified": True, "owned": 1}]},
        {"page": "production_cooking", "recipe_verified": True, "owned_product": 2,
         "materials": [{"key": "biscuit_material", "owned": 1, "required": 4}]},
        {"page": "production_cooking", "recipe_verified": False, "owned_product": 999},
        {"page": "farm_seeds", "destination_verified": True, "icon_verified": True,
         "seed": "wheat", "owned": 432},
        {"page": "farm_seeds", "destination_verified": True, "icon_verified": False,
         "seed": "wheat", "owned": 999},
    ]}, "after": {"page": "home_food", "inventory_verified": True,
                  "food": [175, 12400], "items": []}}
    # Absence from a scrolled inventory is not evidence of zero stock.
    assert metrics.observed_values(report) == {
        "food": 175, "biscuits": 2, "wheat": 1, "wheat_seeds": 432}


def test_weekly_limits_ignore_missing_setup_counter():
    states = [{"limits": {"weekly_claims": {"remaining": 3, "verified": True}}},
              {"limits": {"weekly_claims": {"remaining": None, "verified": False}}},
              {"limits": {"weekly_claims": {"remaining": 2, "verified": True}}}]
    assert metrics.observed_values({"states": states}) == {"weekly_claims": 2}
