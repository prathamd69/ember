"""Public API schemas (Pydantic v2).

These are the wire contract shared with the frontend. Private DB-only fields
(contact, donor details, change markers, internal flags) never appear here.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

UUID4_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
TIMESTAMP_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$"

# ---------- reusable field types ----------

EntityId = Annotated[
    str,
    Field(pattern=UUID4_PATTERN, examples=["10000000-0000-4000-8000-000000000001"]),
]
RegionId = Annotated[str, Field(min_length=1, max_length=64, examples=["demo-north"])]
ItemType = Annotated[
    str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$", examples=["blanket"])
]
Timestamp = Annotated[
    str, Field(pattern=TIMESTAMP_PATTERN, examples=["2026-12-19T10:00:00Z"])
]
# strict=True rejects booleans, fractions and numeric strings like "10".
PositiveQty = Annotated[int, Field(strict=True, gt=0, examples=[10])]
Count = Annotated[int, Field(ge=0)]
Urgency = Annotated[int, Field(strict=True, ge=1, le=3)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class _Request(BaseModel):
    """Request bodies reject unknown fields so typos fail loudly."""

    model_config = ConfigDict(extra="forbid")


# ---------- enums ----------


class SiteType(StrEnum):
    POINT = "POINT"
    SHELTER = "SHELTER"


class ClaimStatus(StrEnum):
    CLAIMED = "CLAIMED"
    PICKED_UP = "PICKED_UP"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    CONFIRMED = "CONFIRMED"
    DISPUTED = "DISPUTED"


class AlertType(StrEnum):
    NEED_CHANGED = "NEED_CHANGED"


class Confidence(StrEnum):
    HIGH = "HIGH"
    LOW = "LOW"


# ---------- regions, sites, volunteers ----------


class LatLon(BaseModel):
    lat: Latitude
    lon: Longitude


class RegionSummary(BaseModel):
    region_id: RegionId
    name: str
    center: LatLon
    zoom: int
    item_types: list[ItemType]
    cold_index: float = Field(ge=0, le=1)
    cold_index_updated_at: Timestamp | None = None


class Site(BaseModel):
    site_id: EntityId
    type: SiteType
    region_id: RegionId
    name: str
    lat: Latitude
    lon: Longitude


class VolunteerSummary(BaseModel):
    volunteer_id: EntityId
    name: str
    vehicle_capacity: PositiveQty


# ---------- board ----------


class StockRow(BaseModel):
    point_id: EntityId
    item_type: ItemType
    region_id: RegionId
    available: Count
    reserved: Count
    delivered: Count
    donated: Count
    updated_at: Timestamp


class NeedRow(BaseModel):
    shelter_id: EntityId
    item_type: ItemType
    region_id: RegionId
    need_remaining: Count
    in_transit: Count
    delivered: Count
    urgency: Urgency
    priority: float = Field(
        ge=0, description="need_remaining x urgency x (1 + 2 x cold_index)"
    )
    updated_at: Timestamp


class Board(BaseModel):
    region: RegionSummary
    sites: list[Site]
    stock: list[StockRow]
    needs: list[NeedRow]
    cold_index: float = Field(ge=0, le=1)
    as_of: Timestamp


# ---------- donations and needs ----------


class DonationRequest(_Request):
    point_id: EntityId
    item_type: ItemType
    qty: PositiveQty
    donor_name: str | None = Field(default=None, max_length=100)

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "point_id": "10000000-0000-4000-8000-000000000001",
                    "item_type": "blanket",
                    "qty": 20,
                }
            ]
        },
    )


class NeedAdjustRequest(_Request):
    shelter_id: EntityId
    item_type: ItemType
    delta: int = Field(strict=True, description="Signed change to need_remaining.")
    urgency: Urgency | None = None

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "shelter_id": "20000000-0000-4000-8000-000000000001",
                    "item_type": "blanket",
                    "delta": 10,
                    "urgency": 3,
                }
            ]
        },
    )

    @model_validator(mode="after")
    def _zero_only_with_urgency(self) -> "NeedAdjustRequest":
        if self.delta == 0 and self.urgency is None:
            raise ValueError("delta may be 0 only when urgency is supplied")
        return self


# ---------- claims ----------


class ClaimCreateRequest(_Request):
    claim_id: EntityId
    volunteer_id: EntityId
    point_id: EntityId
    shelter_id: EntityId
    item_type: ItemType
    qty: PositiveQty

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "claim_id": "40000000-0000-4000-8000-000000000001",
                    "volunteer_id": "30000000-0000-4000-8000-000000000001",
                    "point_id": "10000000-0000-4000-8000-000000000001",
                    "shelter_id": "20000000-0000-4000-8000-000000000001",
                    "item_type": "blanket",
                    "qty": 10,
                }
            ]
        },
    )


class DeliverRequest(_Request):
    qty_reported: PositiveQty


class ConfirmRequest(_Request):
    qty_received: PositiveQty


class Claim(BaseModel):
    claim_id: EntityId
    volunteer_id: EntityId
    point_id: EntityId
    shelter_id: EntityId
    region_id: RegionId
    item_type: ItemType
    qty: PositiveQty
    status: ClaimStatus
    created_at: Timestamp
    expires_at: Timestamp
    updated_at: Timestamp
    qty_reported: PositiveQty | None = None
    qty_received: PositiveQty | None = None


# ---------- P1: alerts, suggestions, intake ----------


class AlertPayload(BaseModel):
    shelter_id: EntityId
    item_type: ItemType
    extra_qty: PositiveQty
    suggested_point_id: EntityId
    extra_km: float = Field(ge=0, description="Estimated, not live traffic.")


class Alert(BaseModel):
    alert_id: EntityId
    type: AlertType
    message: str
    payload: AlertPayload
    created_at: Timestamp


class SuggestedStop(BaseModel):
    point: Site
    shelter: Site
    item_type: ItemType
    qty: PositiveQty
    km: float = Field(ge=0, description="Estimated distance, not live traffic.")


class RunSuggestion(BaseModel):
    stops: list[SuggestedStop] = Field(max_length=3)


class IntakeRequest(_Request):
    point_id: EntityId
    text: str = Field(min_length=1, max_length=1000)


class IntakeItem(BaseModel):
    item_type: ItemType
    qty: PositiveQty


class IntakePreview(BaseModel):
    items: list[IntakeItem]
    confidence: Confidence
    needs_confirmation: Literal[True] = True


# ---------- invariant health ----------


class InvariantViolation(BaseModel):
    code: str = Field(examples=["POINT_BALANCE_MISMATCH"])
    keys: dict[str, str]
    expected: int
    actual: int


class InvariantReport(BaseModel):
    ok: bool
    violations: list[InvariantViolation]
    checked_at: Timestamp
