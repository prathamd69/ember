"""Greedy run planner (spec 7.4). Pure functions: no database, no clock.

Inputs are plain dicts already loaded by core.suggest. Nothing here reserves
stock. A suggestion is only advice; the volunteer still has to create each
claim, and only that conditional write decides who gets the stock.
"""

from dataclasses import dataclass
from datetime import datetime
from math import ceil
from typing import Any

from core.geo import haversine_km, trip_km

MAX_LEGS = 3
POINT_SHORTLIST = 10  # nearest stocked points per item
SHELTER_SHORTLIST = 20  # most urgent, then nearest, shelters per item
SEVERE_COLD = 0.70  # cold_index at or above this is "severe cold"
SEVERE_LOAD_SHARE = 0.80  # in severe cold keep loads >= ceil(0.8 x best q)
COLD_STALE_SECONDS = 3 * 3600  # older weather = two missed hourly updates
ACTIVE_STATUSES = frozenset({"CLAIMED", "PICKED_UP"})


@dataclass(frozen=True)
class Leg:
    point_id: str
    shelter_id: str
    item_type: str
    qty: int
    km: float


@dataclass(frozen=True)
class _Candidate:
    point_id: str
    shelter_id: str
    item_type: str
    qty: int
    urgency: int
    km: float


def remaining_capacity(vehicle_capacity: int, claims: list[dict[str, Any]]) -> int:
    """Capacity minus the volunteer's active (CLAIMED / PICKED_UP) loads."""
    active = sum(c["qty"] for c in claims if c.get("status") in ACTIVE_STATUSES)
    return max(0, vehicle_capacity - active)


def severe_cold(region: dict[str, Any], now: datetime) -> bool:
    """True only with a fresh weather reading at or above the threshold.

    Missing, broken or stale weather means normal mode (spec: preserve urgency).
    """
    value = region.get("cold_index")
    stamp = region.get("cold_index_updated_at")
    if not isinstance(value, int | float) or not isinstance(stamp, str):
        return False
    try:
        updated = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if updated.tzinfo is None:
        return False
    age = (now - updated).total_seconds()
    if age < 0 or age > COLD_STALE_SECONDS:
        return False
    return SEVERE_COLD <= value <= 1


def _pos(site: dict[str, Any]) -> tuple[float, float]:
    return (float(site["lat"]), float(site["lon"]))


def _shortlist(
    origin: tuple[float, float],
    points: list[tuple[str, int]],
    shelters: list[tuple[str, int, int]],
    sites: dict[str, dict[str, Any]],
) -> tuple[list[tuple[str, int]], list[tuple[str, int, int]]]:
    """Keep the nearest points and the most urgent / nearest shelters."""

    def dist(site_id: str) -> float:
        return haversine_km(*origin, *_pos(sites[site_id]))

    near_points = sorted(points, key=lambda p: (dist(p[0]), p[0]))[:POINT_SHORTLIST]
    top_shelters = sorted(shelters, key=lambda s: (-s[2], dist(s[0]), s[0]))[
        :SHELTER_SHORTLIST
    ]
    return near_points, top_shelters


def _candidates(
    origin: tuple[float, float],
    item: str,
    points: list[tuple[str, int]],
    shelters: list[tuple[str, int, int]],
    sites: dict[str, dict[str, Any]],
    capacity: int,
) -> list[_Candidate]:
    out = []
    for point_id, avail in points:
        for shelter_id, need, urgency in shelters:
            qty = min(avail, need, capacity)
            if qty <= 0:
                continue
            km = trip_km(origin, _pos(sites[point_id]), _pos(sites[shelter_id]))
            out.append(_Candidate(point_id, shelter_id, item, qty, urgency, km))
    return out


def _pick(candidates: list[_Candidate], severe: bool) -> _Candidate | None:
    if not candidates:
        return None
    if severe:
        best_q = max(c.qty for c in candidates)
        floor = ceil(SEVERE_LOAD_SHARE * best_q)
        pool = [c for c in candidates if c.qty >= floor]
        key = lambda c: (-c.urgency, -c.qty, c.km, c.point_id, c.shelter_id)
    else:
        pool = candidates
        key = lambda c: (-c.qty, -c.urgency, c.km, c.point_id, c.shelter_id)
    return min(pool, key=key)


def plan_run(
    *,
    origin: tuple[float, float],
    capacity: int,
    sites: dict[str, dict[str, Any]],
    stock: list[dict[str, Any]],
    needs: list[dict[str, Any]],
    item_types: list[str],
    severe: bool,
) -> list[Leg]:
    """Build up to three legs in memory, updating simulated balances each time.

    `sites` maps site_id -> site row; stock rows must be POINTs and need rows
    SHELTERs of the same region, or they are ignored. After the first leg,
    later legs keep the same item type so loads are never mixed.
    """
    allowed = set(item_types)
    avail: dict[tuple[str, str], int] = {}
    for row in stock:
        site = sites.get(row["point_id"])
        if site and site.get("type") == "POINT" and row["item_type"] in allowed:
            avail[(row["point_id"], row["item_type"])] = int(row["available"])
    need: dict[tuple[str, str], int] = {}
    urgency: dict[tuple[str, str], int] = {}
    for row in needs:
        site = sites.get(row["shelter_id"])
        if site and site.get("type") == "SHELTER" and row["item_type"] in allowed:
            key = (row["shelter_id"], row["item_type"])
            need[key] = int(row["need_remaining"])
            urgency[key] = int(row["urgency"])

    legs: list[Leg] = []
    locked_item: str | None = None
    while len(legs) < MAX_LEGS and capacity > 0:
        pool: list[_Candidate] = []
        for item in sorted(allowed):
            if locked_item is not None and item != locked_item:
                continue
            points = [(p, a) for (p, i), a in avail.items() if i == item and a > 0]
            shelters = [
                (s, n, urgency[(s, i)])
                for (s, i), n in need.items()
                if i == item and n > 0
            ]
            if not points or not shelters:
                continue
            # Shortlists hold only rows with stock / need > 0, so they are
            # never empty when a feasible pair exists (no widening needed).
            short_p, short_s = _shortlist(origin, points, shelters, sites)
            pool.extend(_candidates(origin, item, short_p, short_s, sites, capacity))
        choice = _pick(pool, severe)
        if choice is None:
            break
        legs.append(
            Leg(
                choice.point_id,
                choice.shelter_id,
                choice.item_type,
                choice.qty,
                round(choice.km, 2),
            )
        )
        avail[(choice.point_id, choice.item_type)] -= choice.qty
        need[(choice.shelter_id, choice.item_type)] -= choice.qty
        capacity -= choice.qty
        locked_item = choice.item_type
        origin = _pos(sites[choice.shelter_id])
    return legs
