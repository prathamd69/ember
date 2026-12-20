"""Hourly weather -> cold_index for every region (pipelines/weather/handler.py).

cold_index = clamp((cold_threshold_c - min_temp_next_24h) / cold_threshold_c, 0, 1)
On any failure the last good value is kept (never overwritten with null).
"""
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3

table = boto3.resource("dynamodb").Table(os.environ["TABLE_REGIONS"])
URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat}&longitude={lon}&hourly=temperature_2m&forecast_days=2&timezone=UTC"
)


def _point(region):
    # supports flat (weather_lat/weather_lon) and nested (weather_point) region records
    wp = region.get("weather_point") or {}
    lat = region.get("weather_lat", wp.get("lat", region.get("center_lat")))
    lon = region.get("weather_lon", wp.get("lon", region.get("center_lon")))
    return float(lat), float(lon)


def min_temp_next_24h(lat, lon):
    with urllib.request.urlopen(URL.format(lat=lat, lon=lon), timeout=10) as r:
        data = json.load(r)
    now = datetime.now(timezone.utc)
    end = now + timedelta(hours=24)
    temps = []
    for t, v in zip(data["hourly"]["time"], data["hourly"]["temperature_2m"]):
        ts = datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
        if now - timedelta(hours=1) <= ts <= end and v is not None:
            temps.append(float(v))
    if not temps:
        raise ValueError("no forecast points in window")
    return min(temps)


def lambda_handler(event, context):
    results = {}
    for region in table.scan()["Items"]:
        rid = region["region_id"]
        try:
            lat, lon = _point(region)
            threshold = float(region.get("cold_threshold_c", 15))
            min_t = min_temp_next_24h(lat, lon)
            idx = max(0.0, min(1.0, (threshold - min_t) / threshold))
            table.update_item(
                Key={"region_id": rid},
                UpdateExpression="SET cold_index = :c, cold_index_updated_at = :u",
                ExpressionAttributeValues={
                    ":c": Decimal(str(round(idx, 3))),
                    ":u": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                },
            )
            results[rid] = {"min_temp_c": min_t, "cold_index": round(idx, 3)}
        except Exception as e:  # keep last good value
            print(f"weather update failed for {rid}: {e}")
            results[rid] = {"error": str(e)}
    print(json.dumps(results))
    return results
