import random
from datetime import datetime, timezone

import pytest

from bot.utils.mapshuffle import (
    eligible_maps,
    mapshuffle_settings,
    next_run_delay,
    parse_shuffle_time,
    plan_shuffle,
)

POOL = {f"map{i}": f"UGC{1000 + i}" for i in range(10)}  # 10 workshop maps


def rng(seed=1):
    return random.Random(seed)


# --- eligible_maps ---------------------------------------------------------


def test_eligible_maps_skips_non_workshop_and_excluded_and_duplicates():
    pool = {
        "cache": "UGC1695916905",
        "cache_again": "UGC1695916905",  # same map under a second alias
        "dust": "UGC1664873782",
        "Quest_items": "SVR_Cheeto_Items",  # not a map
        "datacenter": "datacenter",  # stock map name, not a UGC id
        "skipme": "UGC1",
    }
    maps = eligible_maps(pool, exclude=["SKIPME"])
    assert maps == {"UGC1695916905": "cache", "UGC1664873782": "dust"}


# --- plan_shuffle ----------------------------------------------------------


def test_picks_requested_count_of_distinct_maps_in_push():
    plan = plan_shuffle(current=[], pool=POOL, count=6, rng=rng())
    ids = [m for _, m in plan.picks]
    assert len(ids) == 6 and len(set(ids)) == 6
    assert set(ids) <= set(POOL.values())
    assert plan.to_add == ids
    assert plan.to_remove == []
    assert plan.warnings == []


def test_same_seed_same_result():
    a = plan_shuffle([], POOL, rng=rng(42))
    b = plan_shuffle([], POOL, rng=rng(42))
    assert a == b


def test_removes_every_current_map_not_picked_including_stock_and_other_modes():
    current = [("datacenter", "SND"), ("UGC9999", "PUSH"), ("UGC1000", "TDM")]
    plan = plan_shuffle(current, POOL, count=6, rng=rng())
    picked = {m for _, m in plan.picks}
    assert ("datacenter", "SND") in plan.to_remove
    assert ("UGC9999", "PUSH") in plan.to_remove
    # UGC1000 is in the rotation but in TDM, so even if picked it must be removed and re-added in PUSH
    assert ("UGC1000", "TDM") in plan.to_remove
    assert set(plan.to_add) == picked


def test_avoid_repeats_prefers_maps_not_in_todays_rotation():
    current = [(f"UGC{1000 + i}", "PUSH") for i in range(4)]  # 4 of the 10 in use today
    plan = plan_shuffle(current, POOL, count=6, avoid_repeats=True, rng=rng())
    picked = {m for _, m in plan.picks}
    assert picked == {f"UGC{1000 + i}" for i in range(4, 10)}
    assert {m for m, _ in plan.to_remove} == {f"UGC{1000 + i}" for i in range(4)}
    assert plan.warnings == []


def test_avoid_repeats_tops_up_from_today_when_pool_too_small():
    current = [(f"UGC{1000 + i}", "PUSH") for i in range(6)]  # only 4 fresh maps remain
    plan = plan_shuffle(current, POOL, count=6, avoid_repeats=True, rng=rng())
    picked = {m for _, m in plan.picks}
    assert {f"UGC{1000 + i}" for i in range(6, 10)} <= picked
    assert len(picked) == 6
    kept = picked & {m for m, _ in current}
    assert len(kept) == 2
    # maps kept from today are neither removed nor re-added
    assert not kept & set(plan.to_add)
    assert not kept & {m for m, _ in plan.to_remove}
    assert plan.warnings


def test_without_avoid_repeats_overlap_is_left_in_place():
    current = [(m, "PUSH") for m in POOL.values()]  # every map already in rotation
    plan = plan_shuffle(current, POOL, count=6, avoid_repeats=False, rng=rng())
    assert plan.to_add == []  # all picks already present in PUSH
    assert len(plan.to_remove) == 4


def test_pool_smaller_than_count_uses_all_with_warning():
    pool = {"a": "UGC1", "b": "UGC2", "c": "UGC3"}
    plan = plan_shuffle([], pool, count=6, rng=rng())
    assert {m for _, m in plan.picks} == {"UGC1", "UGC2", "UGC3"}
    assert plan.warnings


def test_no_eligible_maps_changes_nothing():
    plan = plan_shuffle([("UGC5", "PUSH")], {"q": "SVR_Cheeto_Items"}, rng=rng())
    assert plan.picks == [] and plan.to_add == [] and plan.to_remove == []
    assert plan.warnings


def test_mode_comparison_is_case_insensitive():
    plan = plan_shuffle([("UGC1000", "push")], {"a": "UGC1000"}, count=1, game_mode="PUSH", rng=rng())
    assert plan.to_add == [] and plan.to_remove == []


# --- scheduling ------------------------------------------------------------


def utc(h, m, s=0):
    return datetime(2026, 11, 28, h, m, s, tzinfo=timezone.utc)


def test_next_run_later_today():
    assert next_run_delay("05:00", now=utc(4, 30)) == 30 * 60


def test_next_run_tomorrow_when_time_has_passed():
    assert next_run_delay("05:00", now=utc(6, 0)) == 23 * 3600


def test_exactly_at_shuffle_time_waits_a_full_day():
    assert next_run_delay("05:00", now=utc(5, 0)) == 24 * 3600


@pytest.mark.parametrize("bad", ["5", "25:00", "05:60", "5:0", "noon", "", None])
def test_invalid_shuffle_time_rejected(bad):
    with pytest.raises(ValueError):
        parse_shuffle_time(bad)


def test_settings_defaults():
    s = mapshuffle_settings({"type": "mapshuffle", "servers": ["push1"], "shuffle_time": "05:00"})
    assert s["count"] == 6
    assert s["game_mode"] == "PUSH"
    assert s["avoid_repeats"] is True
    assert s["dry_run"] is False
    assert s["exclude"] == []
