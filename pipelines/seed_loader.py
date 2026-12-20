"""Region seed loader.

Usage (from the repo root):
    python -m pipelines.seed_loader --region delhi --env dev
    python -m pipelines.seed_loader --region delhi --env dev --reset
    python -m pipelines.seed_loader --region delhi --env dev --dry-run

Reads pipelines/regions/<region>/{region.json, sites.csv, demo.json (optional)}.

Rules:
- regions/sites/volunteers are upserted (safe to rerun). A region update never
  touches cold_index / cold_index_updated_at (the weather job owns those).
- stock/needs rows are created only if missing, so a rerun never resets live
  counters during a demo. --reset overwrites them AND deletes the region's
  claims and the region volunteers' alerts, so the invariants still hold.
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

REGIONS_DIR = Path(__file__).parent / "regions"


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def dec(x):
    return Decimal(str(x))


def table_name(env, name):
    return os.environ.get(f"TABLE_{name.upper()}") or f"ember-{env}-{name}"


class SeedError(Exception):
    pass


def load_region(region_id):
    folder = REGIONS_DIR / region_id
    if not folder.is_dir():
        raise SeedError(f"region folder not found: {folder}")
    cfg = json.loads((folder / "region.json").read_text(encoding="utf-8"))
    for key in ("region_id", "name", "center", "zoom", "item_types", "claim_ttl_seconds",
                "cold_threshold_c", "weather_point"):
        if key not in cfg:
            raise SeedError(f"region.json missing '{key}'")
    if cfg["region_id"] != region_id:
        raise SeedError(f"region.json region_id '{cfg['region_id']}' != folder '{region_id}'")
    if not cfg["item_types"]:
        raise SeedError("item_types is empty")

    sites = []
    with open(folder / "sites.csv", newline="", encoding="utf-8") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            try:
                site = {
                    "site_id": row["site_id"].strip(),
                    "type": row["type"].strip().upper(),
                    "name": row["name"].strip(),
                    "lat": float(row["lat"]),
                    "lon": float(row["lon"]),
                    "contact": (row.get("contact") or "").strip(),
                }
            except (KeyError, ValueError) as e:
                raise SeedError(f"sites.csv line {n}: {e}")
            if not site["site_id"] or not site["name"]:
                raise SeedError(f"sites.csv line {n}: site_id and name are required")
            if site["type"] not in ("SHELTER", "POINT"):
                raise SeedError(f"sites.csv line {n}: type must be SHELTER or POINT")
            if not (-90 <= site["lat"] <= 90 and -180 <= site["lon"] <= 180):
                raise SeedError(f"sites.csv line {n}: lat/lon out of range")
            sites.append(site)
    ids = [s["site_id"] for s in sites]
    if len(ids) != len(set(ids)):
        raise SeedError("duplicate site_id in sites.csv")

    demo_path = folder / "demo.json"
    demo = json.loads(demo_path.read_text(encoding="utf-8")) if demo_path.exists() else {}
    by_id = {s["site_id"]: s for s in sites}
    for pid, items in demo.get("stock", {}).items():
        if pid not in by_id or by_id[pid]["type"] != "POINT":
            raise SeedError(f"demo stock refers to unknown POINT '{pid}'")
        for item, q in items.items():
            if item not in cfg["item_types"] or not isinstance(q, int) or q < 0:
                raise SeedError(f"demo stock {pid}/{item}: bad item or quantity")
    for sid, items in demo.get("needs", {}).items():
        if sid not in by_id or by_id[sid]["type"] != "SHELTER":
            raise SeedError(f"demo needs refers to unknown SHELTER '{sid}'")
        for item, v in items.items():
            if item not in cfg["item_types"] or v.get("qty", -1) < 0 or v.get("urgency") not in (1, 2, 3):
                raise SeedError(f"demo needs {sid}/{item}: bad item, qty or urgency (1-3)")
    for v in demo.get("volunteers", []):
        for key in ("volunteer_id", "name", "vehicle_capacity", "lat", "lon"):
            if key not in v:
                raise SeedError(f"demo volunteer missing '{key}'")
    return cfg, sites, demo


def build_items(cfg, sites, demo):
    rid = cfg["region_id"]
    ts = now_iso()
    site_items = [
        {"site_id": s["site_id"], "type": s["type"], "name": s["name"], "lat": dec(s["lat"]),
         "lon": dec(s["lon"]), "region_id": rid, **({"contact": s["contact"]} if s["contact"] else {})}
        for s in sites
    ]
    stock_items, need_items = [], []
    for s in sites:
        for item in cfg["item_types"]:
            if s["type"] == "POINT":
                q = demo.get("stock", {}).get(s["site_id"], {}).get(item, 0)
                stock_items.append({"point_id": s["site_id"], "item_type": item, "available": q,
                                    "reserved": 0, "delivered": 0, "donated": q,
                                    "region_id": rid, "updated_at": ts})
            else:
                v = demo.get("needs", {}).get(s["site_id"], {}).get(item, {})
                need_items.append({"shelter_id": s["site_id"], "item_type": item,
                                   "need_remaining": v.get("qty", 0), "in_transit": 0, "delivered": 0,
                                   "urgency": v.get("urgency", 1), "region_id": rid, "updated_at": ts})
    vol_items = [
        {"volunteer_id": v["volunteer_id"], "name": v["name"], "region_id": rid,
         "vehicle_capacity": int(v["vehicle_capacity"]), "lat": dec(v["lat"]), "lon": dec(v["lon"])}
        for v in demo.get("volunteers", [])
    ]
    return site_items, stock_items, need_items, vol_items


def upsert_region(table, cfg):
    fields = {
        "name": cfg["name"],
        "center_lat": dec(cfg["center"]["lat"]),
        "center_lon": dec(cfg["center"]["lon"]),
        "zoom": int(cfg["zoom"]),
        "item_types": list(cfg["item_types"]),
        "claim_ttl_seconds": int(cfg["claim_ttl_seconds"]),
        "cold_threshold_c": dec(cfg["cold_threshold_c"]),
        "weather_lat": dec(cfg["weather_point"]["lat"]),
        "weather_lon": dec(cfg["weather_point"]["lon"]),
    }
    names = {f"#f{i}": k for i, k in enumerate(fields)}
    values = {f":v{i}": v for i, v in enumerate(fields.values())}
    expr = "SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(fields)))
    table.update_item(Key={"region_id": cfg["region_id"]}, UpdateExpression=expr,
                      ExpressionAttributeNames=names, ExpressionAttributeValues=values)


def put_if_missing(table, item, key_attr):
    try:
        table.put_item(Item=item, ConditionExpression=f"attribute_not_exists({key_attr})")
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def reset_region(tables, region_id, vol_ids):
    removed_claims = removed_alerts = 0
    kwargs = {"IndexName": "by_region", "KeyConditionExpression": Key("region_id").eq(region_id)}
    while True:
        resp = tables["claims"].query(**kwargs)
        for c in resp["Items"]:
            tables["claims"].delete_item(Key={"claim_id": c["claim_id"]})
            removed_claims += 1
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    for vid in vol_ids:
        kw = {"KeyConditionExpression": Key("volunteer_id").eq(vid)}
        while True:
            resp = tables["alerts"].query(**kw)
            for a in resp["Items"]:
                tables["alerts"].delete_item(Key={"volunteer_id": vid, "created_at": a["created_at"]})
                removed_alerts += 1
            if "LastEvaluatedKey" not in resp:
                break
            kw["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return removed_claims, removed_alerts


def run(region_id, env, reset=False, dry_run=False, aws_region=None):
    cfg, sites, demo = load_region(region_id)
    site_items, stock_items, need_items, vol_items = build_items(cfg, sites, demo)
    print(f"region {region_id}: {len(site_items)} sites, {len(stock_items)} stock rows, "
          f"{len(need_items)} need rows, {len(vol_items)} volunteers")
    if dry_run:
        print("dry run: nothing written")
        return

    ddb = boto3.resource("dynamodb", region_name=aws_region) if aws_region else boto3.resource("dynamodb")
    names = ("regions", "sites", "stock", "needs", "volunteers", "claims", "alerts")
    tables = {n: ddb.Table(table_name(env, n)) for n in names}

    if reset:
        c, a = reset_region(tables, region_id, [v["volunteer_id"] for v in vol_items])
        print(f"reset: deleted {c} claims and {a} alerts")

    upsert_region(tables["regions"], cfg)
    with tables["sites"].batch_writer() as b:
        for it in site_items:
            b.put_item(Item=it)
    with tables["volunteers"].batch_writer() as b:
        for it in vol_items:
            b.put_item(Item=it)

    created = skipped = 0
    for tname, items, key_attr in (("stock", stock_items, "point_id"), ("needs", need_items, "shelter_id")):
        for it in items:
            if reset:
                tables[tname].put_item(Item=it)
                created += 1
            elif put_if_missing(tables[tname], it, key_attr):
                created += 1
            else:
                skipped += 1
    print(f"stock/needs rows written: {created}, kept existing: {skipped}")
    print("done")


def main(argv=None):
    p = argparse.ArgumentParser(description="Load a region folder into the Ember DynamoDB tables")
    p.add_argument("--region", required=True, help="folder name under pipelines/regions/")
    p.add_argument("--env", default="dev")
    p.add_argument("--reset", action="store_true",
                   help="overwrite stock/needs and delete this region's claims and alerts")
    p.add_argument("--dry-run", action="store_true", help="validate and count only")
    p.add_argument("--aws-region", default=None, help="AWS region (default: from your profile)")
    args = p.parse_args(argv)
    try:
        run(args.region, args.env, args.reset, args.dry_run, args.aws_region)
    except SeedError as e:
        print(f"seed error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
