"""Offline lifecycle replays. No ADB or Android instance is needed."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from module import lifecycle
from module.vision import classify as classify_rgb

GAME, HOME = "com.manjuu.promilia", "com.android.launcher3"
START, CLOSE = (640, 555), (1237, 36)


class Clock:
    def __init__(self):
        self.t = 0

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class Device:
    serial = "offline"

    def __init__(self, frames, running=True):
        self.frames = iter(frames)
        self.current = None
        self.running = running
        self.commands = []

    def foreground_package(self):
        self.current = next(self.frames, self.current)
        assert self.current is not None, "missing initial frame"
        return self.current[0]

    def game_running(self):
        return self.running

    def launch_game(self):
        self.commands.append("launch_game")
        self.running = True

    def stop_game(self):
        self.commands.append("stop_game")
        self.running = False

    def screenshot(self):
        assert self.current[0] == GAME
        return self.current[1]

    def tap(self, x, y):
        assert self.current[0] == GAME
        assert (self.current[1], (x, y)) in (("title", START), ("map", CLOSE),
                                              ("settings", CLOSE), ("main_menu", CLOSE))
        self.commands.append((x, y))


def frames(*pages):
    return [(GAME, page) for page in pages]


@pytest.fixture
def run(monkeypatch):
    def classify(page):
        return {"page": page, "reason": "weak_anchors" if page == "unknown" else "matched",
                "anchors": {"close": 0.95} if page == "main_menu" else {},
                "confidence": 0.0 if page == "unknown" else 0.95}

    monkeypatch.setattr(lifecycle, "classify", classify)

    def call(device, clock=None, **kwargs):
        timer = clock or Clock()
        report = lifecycle.ensure_world(device, clock=timer.now, sleep=timer.sleep, **kwargs)
        json.dumps(report, allow_nan=False)
        assert report["human_takeover"] is (not (report["ok"] or report["retryable"]))
        for event in report["events"]:
            if "xy" in event:
                i = event["evidence_index"]
                assert i >= 1
                source = {"start_title": "title", "close_map": "map", "close_settings": "settings",
                          "close_menu": "main_menu"}[event["action"]]
                for sample in report["evidence"][i-1:i+1]:
                    assert (sample["package"], sample["page"]) == (GAME, source)
        return report

    return call


def test_world_fast_path(run):
    d = Device(frames("world"))
    r = run(d)
    assert r["ok"] and r["reason"] == "world_confirmed"
    assert (r["entry"], r["route"]) == ("already_running", ["world"])
    assert len(r["evidence"]) == 1 and r["elapsed_s"] == 0
    assert r["events"] == d.commands == []


@pytest.mark.parametrize("running", [False, True])
def test_cold_or_background_game_on_home(run, running):
    d = Device([(HOME, None), (None, None), (HOME, None)]
               + frames(*(["unknown"] * 24), "title", "title", "loading", "world", "world"),
               running=running)
    r = run(d)
    assert r["ok"] and r["elapsed_s"] >= 30
    assert r["entry"] == ("resume_from_home" if running else "cold_launch")
    assert r["route"] == ["title", "world"]
    assert d.commands == ["launch_game", START]
    assert [e["action"] for e in r["events"]] == ["launch_game", "start_title"]
    assert r["evidence"][0]["running"] is running


def test_known_stopped_client_can_launch_without_home_focus(run):
    d = Device([(None, None)] + frames("world", "world"), running=False)
    assert run(d)["ok"]
    assert d.commands == ["launch_game"]


def test_already_running_at_title_is_not_cold_launch(run):
    d = Device(frames("title", "title", "unknown", "world", "world"))
    r = run(d)
    assert r["ok"] and (r["entry"], r["route"]) == ("already_running", ["title", "world"])
    assert d.commands == [START]


def test_map_closes_only_and_confirms_destination(run):
    d = Device(frames("map", "unknown", "map", "map", "world", "loading", "world", "world"))
    r = run(d)
    assert r["ok"] and d.commands == [CLOSE]
    assert len(r["evidence"]) == 8


def test_settings_to_menu_to_world_verifies_each_leg(run):
    d = Device(frames("settings", "settings", "unknown", "main_menu", "unknown",
                      "main_menu", "main_menu", "world", "world"))
    r = run(d)
    assert r["ok"] and r["route"] == ["settings", "main_menu", "world"]
    assert [(e["action"], e["evidence_index"]) for e in r["events"]] == [
        ("close_settings", 1), ("close_menu", 6)]
    assert d.commands == [CLOSE, CLOSE]


@pytest.mark.parametrize("unexpected", ["map", "world", "title", "unknown", "update"])
def test_settings_never_assumes_close_reached_menu(run, unexpected):
    d = Device(frames("settings", "settings", unexpected))
    r = run(d, timeout=10)
    assert not r["ok"] and d.commands == [CLOSE]
    assert r["final_page"] == unexpected


def capture(name):
    default = Path(__file__).resolve().parents[2] / "state/script-assets"
    store = Path(os.environ.get("APC_CAPTURE_STORE", default))
    metadata = store / "captures" / (name + ".json")
    if not metadata.is_file():
        pytest.skip("private capture unavailable: " + name)
    with Image.open(store / json.loads(metadata.read_text())["original"]) as image:
        return np.array(image.convert("RGB"))


@pytest.mark.parametrize("visible", [True, False])
def test_menu_close_with_real_pixels_requires_visible_control(run, monkeypatch, visible):
    images = {"main_menu": capture("main_menu_01"), "world": capture("world_idle_01")}
    if not visible:
        images["main_menu"][15:61, 1214:1261] = 0
    assert classify_rgb(images["main_menu"])["page"] == "main_menu"
    d = Device(frames("main_menu", "main_menu", "world", "world"))
    monkeypatch.setattr(d, "screenshot", lambda: images[d.current[1]])
    monkeypatch.setattr(lifecycle, "classify", classify_rgb)
    r = run(d)
    assert r["ok"] is visible
    assert d.commands == ([CLOSE] if visible else [])
    assert r["reason"] == ("world_confirmed" if visible else "close_not_visible")


@pytest.mark.parametrize("pages,names,commands", [
    (["title", "title"], ["title_01", "title_02"], ["launch_game", START]),
    (["settings", "settings", "main_menu", "main_menu"],
     ["settings_camera_01", "settings_other_01", "main_menu_01", "main_menu_01"], [CLOSE, CLOSE]),
])
def test_archived_ready_routes(run, monkeypatch, pages, names, commands):
    cold = pages[0] == "title"
    d = Device(([(HOME, None)] if cold else []) + frames(*pages, "world", "world"), running=not cold)
    screenshots = iter(capture(n) for n in [*names, "world_idle_01", "world_idle_02"])
    monkeypatch.setattr(d, "screenshot", lambda: next(screenshots))
    monkeypatch.setattr(lifecycle, "classify", classify_rgb)
    r = run(d)
    assert r["ok"] and r["route"] == [*dict.fromkeys(pages), "world"]
    assert d.commands == commands


def test_preworld_load_needs_no_input(run):
    d = Device(frames("unknown", "pre_world_load", "loading", "world", "world"))
    assert run(d)["ok"]
    assert d.commands == []


def test_default_startup_budget_allows_slow_cold_launch_without_extra_input(run):
    d = Device([(HOME, None)] + frames(*(["unknown"] * 42), "title", "title",
                                     *(["unknown"] * 85), "world", "world"), running=False)
    r = run(d)
    assert r["ok"] and 90 < r["elapsed_s"] < 180
    assert d.commands == ["launch_game", START]
    assert not r["retryable"]


def test_default_unknown_timeout_is_bounded_retryable_observation_only(run):
    d = Device(frames("unknown"))
    r = run(d)
    assert r["elapsed_s"] == 180
    assert r["reason"] == "unknown_page_timeout"
    assert r["retryable"] and not r["ok"] and not r["human_takeover"]
    assert "uncertain" not in r and d.commands == []


def test_explicit_short_timeout_remains_bounded_and_retryable(run):
    d = Device(frames("loading"))
    r = run(d, timeout=5)
    assert r["elapsed_s"] == 5
    assert r["reason"] == "deadline" and r["retryable"]
    assert d.commands == []


@pytest.mark.parametrize("page", ["account_login", "realname", "update", "agreement",
                                  "purchase", "dialog", "unknown"])
def test_never_attempt_input_on_blocker(run, page):
    d = Device(frames("title", page))
    r = run(d, timeout=5)
    assert not r["ok"] and r["final_page"] == page
    assert r["reason"] == ("unknown_page_timeout" if page == "unknown" else "unsupported_page")
    assert r["retryable"] is (page == "unknown")
    assert r["events"] == d.commands == []


@pytest.mark.parametrize("page,xy", [("map", CLOSE), ("title", START)])
def test_retry_once_only_after_continuously_matching_frames(run, page, xy):
    d = Device(frames(page))
    r = run(d)
    assert not r["ok"] and r["reason"] == "retry_limit"
    assert d.commands == [xy, xy]
    assert r["events"][1]["at_s"] - r["events"][0]["at_s"] >= 6


@pytest.mark.parametrize("gap", [(GAME, "unknown"), (None, None)])
def test_loss_of_visual_or_foreground_confirmation_disables_retry(run, gap):
    d = Device(frames("title", "title") + [gap] + frames("title"))
    r = run(d, timeout=15)
    assert not r["ok"] and d.commands == [START]


def test_refuses_input_in_another_package(run):
    d = Device(frames("map") + [(GAME + ".other", "map")])
    r = run(d)
    assert r["reason"] == "unexpected_foreground" and not r["ok"]
    assert d.commands == []


def test_home_after_start_does_not_loop_launch_or_restart(run):
    d = Device([(HOME, None)], running=False)
    r = run(d, timeout=5)
    assert not r["ok"] and r["reason"] == "deadline"
    assert d.commands == ["launch_game"]


def test_restart_stops_the_process_before_launch_and_readiness(run):
    d = Device(frames("title", "title", "loading", "world", "world"))
    r = run(d, restart=True)
    assert r["ok"] and d.commands == ["stop_game", "launch_game", START]
    stop, launch, _ = r["events"]
    assert stop["evidence_index"] is None
    assert r["evidence"][launch["evidence_index"]]["running"] is False


def test_explicit_restart_never_launches_over_an_unconfirmed_stop(run):
    d = Device(frames("world"))
    d.game_running = lambda: True
    r = run(d, restart=True, timeout=4)
    assert not r["ok"] and r["final_page"] == "stopping"
    assert d.commands == ["stop_game"]


@pytest.mark.parametrize("operation", ["launch_game", "stop_game", "tap", "screenshot",
                                       "foreground_package", "game_running"])
def test_transport_failure_stops_without_retry_or_data_leak(run, monkeypatch, operation):
    d = Device([(HOME, None)] if operation in ("launch_game", "game_running") else frames("title"))
    calls = []

    def offline(*args):
        calls.append(args)
        raise TimeoutError("private Android output")

    monkeypatch.setattr(d, operation, offline)
    r = run(d, restart=(operation == "stop_game"))
    assert not r["ok"] and len(calls) == 1 and d.commands == []
    assert r["evidence"][-1]["error_type"] == "TimeoutError"
    assert "private Android output" not in json.dumps(r)
    if operation in ("launch_game", "stop_game", "tap"):
        assert r["events"][-1]["outcome"] == "unconfirmed"


def test_observation_that_crosses_deadline_cannot_authorize_tap(run, monkeypatch):
    timer = Clock()
    d = Device(frames("title"))

    def slow_screenshot():
        timer.sleep(3)
        return "title"

    monkeypatch.setattr(d, "screenshot", slow_screenshot)
    r = run(d, clock=timer, timeout=6)
    assert r["reason"] == "deadline" and not r["ok"]
    assert len(r["evidence"]) == 2 and d.commands == []


@pytest.mark.parametrize("kwargs", [{"restart": "false"}, {"timeout": 0},
                                    {"poll_interval": float("nan")}])
def test_invalid_options_fail_before_any_command(run, kwargs):
    d = Device([])
    with pytest.raises(ValueError):
        run(d, **kwargs)
    assert d.commands == []
