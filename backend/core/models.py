from pydantic import BaseModel


class Center(BaseModel):
    lat: float
    lon: float


class Region(BaseModel):
    region_id: str
    name: str
    center: Center
    zoom: int
    item_types: list[str]
    cold_index: float
