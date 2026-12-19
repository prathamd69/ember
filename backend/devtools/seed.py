"""Demo seed matching the spec's smoke example (region demo-north).

- one point holding 20 blankets, one shelter needing 10 at urgency 3
- two volunteers with capacity 20
For local tests and the local demo only. Pratham owns the real dev seed.
"""

from typing import Any

from core import db

REGION_ID = "demo-north"
POINT_ID = "10000000-0000-4000-8000-000000000001"
SHELTER_ID = "20000000-0000-4000-8000-000000000001"
VOLUNTEER_ID = "30000000-0000-4000-8000-000000000001"
VOLUNTEER_2_ID = "30000000-0000-4000-8000-000000000002"
COORDINATOR_ID = "50000000-0000-4000-8000-000000000001"
SEED_TIME = "2026-12-19T00:00:00.000Z"


def demo_rows() -> dict[str, list[dict[str, Any]]]:
    return {
        "regions": [
            {
                "region_id": REGION_ID,
                "name": "Demo North",
                "center_lat": 28.6139,
                "center_lon": 77.2090,
                "zoom": 11,
                "item_types": ["blanket", "jacket"],
                "claim_ttl_seconds": 900,
                "cold_threshold_c": 10,
                "weather_lat": 28.6139,
                "weather_lon": 77.2090,
                "timezone": "Asia/Kolkata",
                "cold_index": 0,
            }
        ],
        "sites": [
            {
                "site_id": POINT_ID,
                "type": "POINT",
                "region_id": REGION_ID,
                "name": "Demo Point",
                "lat": 28.63,
                "lon": 77.22,
            },
            {
                "site_id": SHELTER_ID,
                "type": "SHELTER",
                "region_id": REGION_ID,
                "name": "Demo Shelter",
                "lat": 28.60,
                "lon": 77.20,
            },
        ],
        "stock": [
            {
                "point_id": POINT_ID,
                "item_type": item,
                "region_id": REGION_ID,
                "available": opening,
                "reserved": 0,
                "delivered": 0,
                "donated": opening,
                "updated_at": SEED_TIME,
            }
            for item, opening in (("blanket", 20), ("jacket", 0))
        ],
        "needs": [
            {
                "shelter_id": SHELTER_ID,
                "item_type": item,
                "region_id": REGION_ID,
                "need_remaining": remaining,
                "in_transit": 0,
                "delivered": 0,
                "urgency": urgency,
                "updated_at": SEED_TIME,
                "change_kind": "SEED",
                "change_id": f"seed-{item}",
            }
            for item, remaining, urgency in (("blanket", 10, 3), ("jacket", 0, 1))
        ],
        "volunteers": [
            {
                "volunteer_id": vid,
                "region_id": REGION_ID,
                "name": name,
                "vehicle_capacity": 20,
                "lat": 28.62,
                "lon": 77.21,
            }
            for vid, name in ((VOLUNTEER_ID, "Asha"), (VOLUNTEER_2_ID, "Ravi"))
        ],
    }


def seed_demo(client: Any, name_for: Any) -> None:
    for table, rows in demo_rows().items():
        for row in rows:
            client.put_item(TableName=name_for(table), Item=db.to_item(row))
