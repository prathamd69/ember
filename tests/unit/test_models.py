import pytest
from pydantic import ValidationError

from core.models import (
    Claim,
    ClaimStatus,
    IntakePreview,
    LatLon,
    NeedAdjustRequest,
    RunSuggestion,
)

SHELTER = "20000000-0000-4000-8000-000000000001"


def test_need_zero_delta_needs_urgency():
    with pytest.raises(ValidationError):
        NeedAdjustRequest(shelter_id=SHELTER, item_type="blanket", delta=0)
    ok = NeedAdjustRequest(shelter_id=SHELTER, item_type="blanket", delta=0, urgency=1)
    assert ok.urgency == 1


def test_need_negative_delta_allowed():
    assert (
        NeedAdjustRequest(shelter_id=SHELTER, item_type="blanket", delta=-3).delta == -3
    )


@pytest.mark.parametrize("lat,lon", [(91, 0), (-91, 0), (0, 181), (float("nan"), 0)])
def test_latlon_bounds(lat, lon):
    with pytest.raises(ValidationError):
        LatLon(lat=lat, lon=lon)


def test_claim_statuses_are_uppercase():
    assert {s.value for s in ClaimStatus} == {
        "CLAIMED",
        "PICKED_UP",
        "DELIVERED",
        "CANCELLED",
        "EXPIRED",
        "CONFIRMED",
        "DISPUTED",
    }


def test_claim_timestamps_must_be_utc_z():
    base = {
        "claim_id": "40000000-0000-4000-8000-000000000001",
        "volunteer_id": "30000000-0000-4000-8000-000000000001",
        "point_id": "10000000-0000-4000-8000-000000000001",
        "shelter_id": SHELTER,
        "region_id": "demo-north",
        "item_type": "blanket",
        "qty": 10,
        "status": "CLAIMED",
        "created_at": "2026-12-19T10:00:00Z",
        "expires_at": "2026-12-19T10:15:00Z",
        "updated_at": "2026-12-19T10:00:00Z",
    }
    assert Claim(**base).status is ClaimStatus.CLAIMED
    with pytest.raises(ValidationError):
        Claim(**{**base, "created_at": "2026-12-19 10:00:00+05:30"})


def test_suggestion_has_at_most_three_stops():
    with pytest.raises(ValidationError):
        RunSuggestion(stops=[{}] * 4)


def test_intake_preview_always_needs_confirmation():
    preview = IntakePreview(items=[], confidence="LOW")
    assert preview.needs_confirmation is True
    with pytest.raises(ValidationError):
        IntakePreview(items=[], confidence="LOW", needs_confirmation=False)
