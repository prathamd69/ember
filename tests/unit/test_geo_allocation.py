"""Pure planner tests: no database."""

from datetime import UTC, datetime, timedelta

import pytest

from core import allocation as alloc
from core.clock import to_iso
from core.geo import haversine_km, trip_km

NOW = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)
ORIGIN = (28.60, 77.20)


def site(site_id, kind, lat, lon=77.20):
    return {"site_id": site_id, "type": kind, "lat": lat, "lon": lon}


def stock(point_id, item, available):
    return {"point_id": point_id, "item_type": item, "available": available}


def need(shelter_id, item, remaining, urgency):
    return {
        "shelter_id": shelter_id,
        "item_type": item,
        "need_remaining": remaining,
        "urgency": urgency,
    }


def plan(sites, stock_rows, need_rows, capacity=20, severe=False, items=None):
    return alloc.plan_run(
        origin=ORIGIN,
        capacity=capacity,
        sites={s["site_id"]: s for s in sites},
        stock=stock_rows,
        needs=need_rows,
        item_types=items or ["blanket", "jacket"],
        severe=severe,
    )


# ---------- geo ----------


def test_haversine_zero_and_known_distance():
    assert haversine_km(28.6, 77.2, 28.6, 77.2) == 0
    # one degree of latitude is about 111.2 km
    assert haversine_km(28.0, 77.2, 29.0, 77.2) == pytest.approx(111.19, abs=0.1)


def test_trip_km_applies_road_factor():
    raw = haversine_km(*ORIGIN, 28.61, 77.2) + haversine_km(28.61, 77.2, 28.62, 77.2)
    assert trip_km(ORIGIN, (28.61, 77.2), (28.62, 77.2)) == pytest.approx(1.3 * raw)


# ---------- capacity ----------


def test_remaining_capacity_counts_only_active_claims():
    claims = [
        {"qty": 5, "status": "CLAIMED"},
        {"qty": 3, "status": "PICKED_UP"},
        {"qty": 9, "status": "DELIVERED"},
        {"qty": 9, "status": "CANCELLED"},
        {"qty": 9, "status": "EXPIRED"},
    ]
    assert alloc.remaining_capacity(20, claims) == 12
    assert alloc.remaining_capacity(6, claims) == 0  # never negative


def test_zero_capacity_gives_no_stops():
    sites = [site("p1", "POINT", 28.61), site("s1", "SHELTER", 28.62)]
    assert (
        plan(sites, [stock("p1", "blanket", 9)], [need("s1", "blanket", 9, 3)], 0) == []
    )


# ---------- candidates ----------


def test_no_feasible_pair_is_a_normal_empty_answer():
    sites = [site("p1", "POINT", 28.61), site("s1", "SHELTER", 28.62)]
    assert plan(sites, [stock("p1", "blanket", 0)], [need("s1", "blanket", 5, 3)]) == []
    assert plan(sites, [stock("p1", "blanket", 5)], [need("s1", "jacket", 5, 3)]) == []
    assert plan(sites, [stock("p1", "blanket", 5)], [need("s1", "blanket", 0, 3)]) == []


def test_qty_is_min_of_stock_need_and_capacity():
    sites = [site("p1", "POINT", 28.61), site("s1", "SHELTER", 28.62)]
    legs = plan(sites, [stock("p1", "blanket", 7)], [need("s1", "blanket", 30, 2)])
    assert [(leg.qty, leg.point_id, leg.shelter_id) for leg in legs] == [
        (7, "p1", "s1")
    ]
    legs = plan(sites, [stock("p1", "blanket", 50)], [need("s1", "blanket", 30, 2)], 12)
    assert legs[0].qty == 12


def test_ignores_wrong_site_types_unknown_sites_and_unlisted_items():
    sites = [site("p1", "SHELTER", 28.61), site("s1", "SHELTER", 28.62)]
    assert plan(sites, [stock("p1", "blanket", 9)], [need("s1", "blanket", 9, 3)]) == []
    sites = [site("p1", "POINT", 28.61)]  # shelter row missing
    assert plan(sites, [stock("p1", "blanket", 9)], [need("s1", "blanket", 9, 3)]) == []
    sites = [site("p1", "POINT", 28.61), site("s1", "SHELTER", 28.62)]
    rows = ([stock("p1", "stove", 9)], [need("s1", "stove", 9, 3)])
    assert plan(sites, *rows) == []  # stove is not a region item


# ---------- ranking ----------


def test_normal_mode_prefers_larger_load_over_urgency():
    sites = [
        site("p1", "POINT", 28.61),
        site("s_big", "SHELTER", 28.70),
        site("s_urgent", "SHELTER", 28.62),
    ]
    legs = plan(
        sites,
        [stock("p1", "blanket", 20)],
        [need("s_big", "blanket", 12, 1), need("s_urgent", "blanket", 8, 3)],
    )
    assert legs[0].shelter_id == "s_big"


def test_normal_mode_breaks_ties_by_urgency_then_distance_then_ids():
    sites = [
        site("p1", "POINT", 28.61),
        site("s_far", "SHELTER", 28.70),
        site("s_near", "SHELTER", 28.62),
        site("s_low", "SHELTER", 28.615),
    ]
    rows = [
        need("s_far", "blanket", 5, 3),
        need("s_near", "blanket", 5, 3),
        need("s_low", "blanket", 5, 1),
    ]
    legs = plan(sites, [stock("p1", "blanket", 5)], rows)
    assert legs[0].shelter_id == "s_near"
    # identical sites: the lower ID wins
    twins = [
        site("p1", "POINT", 28.61),
        site("s_b", "SHELTER", 28.62),
        site("s_a", "SHELTER", 28.62),
    ]
    rows = [need("s_b", "blanket", 5, 3), need("s_a", "blanket", 5, 3)]
    assert plan(twins, [stock("p1", "blanket", 5)], rows)[0].shelter_id == "s_a"


def test_severe_cold_prefers_urgency_among_near_best_loads():
    sites = [
        site("p1", "POINT", 28.61),
        site("s_big", "SHELTER", 28.62),
        site("s_urgent", "SHELTER", 28.70),
        site("s_tiny", "SHELTER", 28.611),
    ]
    rows = [
        need("s_big", "blanket", 10, 1),
        need("s_urgent", "blanket", 8, 3),  # 8 >= ceil(0.8 x 10)
        need("s_tiny", "blanket", 2, 3),  # urgent but too small
    ]
    normal = plan(sites, [stock("p1", "blanket", 10)], rows, capacity=10)
    severe = plan(sites, [stock("p1", "blanket", 10)], rows, capacity=10, severe=True)
    assert normal[0].shelter_id == "s_big"
    assert severe[0].shelter_id == "s_urgent"
    assert all(leg.shelter_id != "s_tiny" for leg in severe[:1])


# ---------- multiple legs ----------


def test_builds_up_to_three_legs_and_updates_simulated_balances():
    sites = [site("p1", "POINT", 28.61)] + [
        site(f"s{i}", "SHELTER", 28.61 + i / 100) for i in range(1, 5)
    ]
    rows = [need(f"s{i}", "blanket", 4, 2) for i in range(1, 5)]
    legs = plan(sites, [stock("p1", "blanket", 100)], rows, capacity=100)
    assert len(legs) == 3
    assert len({leg.shelter_id for leg in legs}) == 3  # each need used once
    assert sum(leg.qty for leg in legs) == 12


def test_capacity_and_stock_run_out_across_legs():
    sites = [
        site("p1", "POINT", 28.61),
        site("s1", "SHELTER", 28.62),
        site("s2", "SHELTER", 28.63),
    ]
    rows = [need("s1", "blanket", 6, 2), need("s2", "blanket", 6, 2)]
    legs = plan(sites, [stock("p1", "blanket", 100)], rows, capacity=8)
    assert [leg.qty for leg in legs] == [6, 2]
    legs = plan(sites, [stock("p1", "blanket", 7)], rows, capacity=50)
    assert [leg.qty for leg in legs] == [6, 1]


def test_later_legs_keep_the_first_item_type():
    sites = [site("p1", "POINT", 28.61), site("s1", "SHELTER", 28.62)]
    legs = plan(
        sites,
        [stock("p1", "blanket", 5), stock("p1", "jacket", 5)],
        [need("s1", "blanket", 5, 2), need("s1", "jacket", 5, 2)],
    )
    assert [leg.item_type for leg in legs] == ["blanket"]


def test_next_leg_starts_from_previous_shelter():
    sites = [
        site("p1", "POINT", 28.61),
        site("s1", "SHELTER", 28.62),
        site("s2", "SHELTER", 28.62),
    ]
    rows = [need("s1", "blanket", 5, 2), need("s2", "blanket", 5, 2)]
    legs = plan(sites, [stock("p1", "blanket", 10)], rows)
    second = trip_km((28.62, 77.20), (28.61, 77.20), (28.62, 77.20))
    assert legs[1].km == round(second, 2)


def test_shortlist_only_looks_at_the_ten_nearest_points():
    # Known trade-off (spec 7.4): a big load at a far 11th point is not seen.
    sites = [site(f"p{i:02d}", "POINT", 28.6 + i / 1000) for i in range(10)]
    sites += [site("p_far", "POINT", 29.5), site("s1", "SHELTER", 28.62)]
    stock_rows = [stock(f"p{i:02d}", "blanket", 1) for i in range(10)]
    stock_rows.append(stock("p_far", "blanket", 50))
    legs = plan(sites, stock_rows, [need("s1", "blanket", 50, 2)], capacity=50)
    assert legs[0].point_id != "p_far"
    # with fewer than ten points nearby, the far one is in range
    legs = plan(sites[9:], stock_rows[9:], [need("s1", "blanket", 50, 2)], capacity=50)
    assert legs[0].point_id == "p_far"


# ---------- weather ----------


def region(cold, age_minutes):
    row = {"cold_index": cold}
    if age_minutes is not None:
        row["cold_index_updated_at"] = to_iso(NOW - timedelta(minutes=age_minutes))
    return row


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (region(0.8, 30), True),
        (region(0.7, 30), True),
        (region(0.69, 30), False),
        (region(0.9, None), False),  # never measured
        (region(0.9, 4 * 60), False),  # stale
        (region(0.9, -10), False),  # future timestamp
        ({"cold_index": 0.9, "cold_index_updated_at": "nonsense"}, False),
        ({"cold_index": "0.9", "cold_index_updated_at": to_iso(NOW)}, False),
        ({"cold_index": 1.5, "cold_index_updated_at": to_iso(NOW)}, False),
    ],
)
def test_severe_cold_needs_fresh_valid_weather(row, expected):
    assert alloc.severe_cold(row, NOW) is expected
