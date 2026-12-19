from core.serializers import need_public, priority, region_cold_index, stock_public


def test_priority_formula():
    assert priority(10, 3, 0.5) == 60.0
    assert priority(10, 3, 0) == 30.0
    assert priority(0, 3, 1) == 0.0


def test_cold_index_neutral_when_missing_or_bad():
    assert region_cold_index({}) == 0.0
    assert region_cold_index({"cold_index": 2}) == 0.0
    assert region_cold_index({"cold_index": 0.7}) == 0.7


def test_need_public_drops_private_fields():
    row = {
        "shelter_id": "20000000-0000-4000-8000-000000000001",
        "item_type": "blanket",
        "region_id": "demo-north",
        "need_remaining": 10,
        "in_transit": 0,
        "delivered": 0,
        "urgency": 3,
        "updated_at": "2026-12-19T00:00:00.000Z",
        "change_kind": "SEED",
        "change_id": "x",
    }
    data = need_public(row, 0.5).model_dump()
    assert data["priority"] == 60.0
    assert "change_kind" not in data and "change_id" not in data


def test_stock_public_drops_private_fields():
    row = {
        "point_id": "10000000-0000-4000-8000-000000000001",
        "item_type": "blanket",
        "region_id": "demo-north",
        "available": 1,
        "reserved": 0,
        "delivered": 0,
        "donated": 1,
        "updated_at": "2026-12-19T00:00:00.000Z",
        "donor_name": "should never be here",
    }
    assert "donor_name" not in stock_public(row).model_dump()
