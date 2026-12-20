"""Donation intake preview (spec 7.5). NEVER writes anything.

- With BEDROCK_MODEL_ID set, ask the model (Converse API) for a JSON draft,
  then validate it strictly: known items only, positive whole quantities.
- Otherwise, or on any model failure or invalid answer, use a small
  dictionary + regex parser and return LOW confidence.
- The result is always a preview (needs_confirmation=true). The UI posts one
  confirmed donation per line through POST /v1/donations.
"""

import json
import logging
import re
from typing import Any

import boto3
from botocore.config import Config

from core.config import Settings
from core.models import Confidence, IntakeItem, IntakePreview, SiteType
from core.sites import get_region, get_site

logger = logging.getLogger("ember")
_clients: dict[str, Any] = {}

MAX_QTY = 10_000  # a single intake line above this is almost certainly a typo
MAX_LOOKAHEAD = 2  # "20 nayi kambal": up to 2 filler words between qty and item

# Hinglish / common aliases -> item type. Only aliases whose target is one of
# the region's item_types are used. A region row can add its own with an
# optional `item_aliases` map, e.g. {"lihaf": "blanket"}.
DEFAULT_ALIASES: dict[str, str] = {
    "kambal": "blanket",
    "kambals": "blanket",
    "kambalein": "blanket",
    "kammal": "blanket",
    "razai": "blanket",
    "rajai": "blanket",
    "blanket": "blanket",
    "blankets": "blanket",
    "jacket": "jacket",
    "jackets": "jacket",
    "jaket": "jacket",
    "sweater": "sweater",
    "sweaters": "sweater",
    "swetar": "sweater",
    "topi": "cap",
    "cap": "cap",
    "caps": "cap",
    "moze": "socks",
    "mozey": "socks",
    "jurab": "socks",
    "socks": "socks",
    "sock": "socks",
    "dastane": "gloves",
    "gloves": "gloves",
    "glove": "gloves",
    "shawl": "shawl",
    "shawls": "shawl",
}

NUMBER_WORDS: dict[str, int] = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3,
    "char": 4, "chaar": 4, "four": 4, "paanch": 5, "panch": 5, "five": 5,
    "chhe": 6, "six": 6, "saat": 7, "seven": 7, "aath": 8, "eight": 8,
    "nau": 9, "nine": 9, "das": 10, "ten": 10, "dozen": 12, "darjan": 12,
    "bees": 20, "twenty": 20, "pachas": 50, "pachaas": 50, "fifty": 50,
    "sau": 100, "hundred": 100,
}  # fmt: skip

SYSTEM_PROMPT = (
    "You turn a donation note (English, Hindi or Hinglish) into JSON. "
    "Reply with JSON only, no prose: "
    '{"items":[{"item_type":"<one of the allowed items>","qty":<whole number>}],'
    '"confidence":"HIGH" or "LOW"}. '
    "Use only these item types: {items}. Skip anything else. "
    "Use LOW when unsure. Never invent quantities."
)


# ---------------------------------------------------------------- clients


def get_bedrock_client(settings: Settings) -> Any:
    if "bedrock" not in _clients:
        settings.require_database()  # same explicit-config rule as DynamoDB
        _clients["bedrock"] = boto3.client(
            "bedrock-runtime",
            region_name=settings.aws_region,
            config=Config(
                connect_timeout=2,
                read_timeout=8,
                retries={"total_max_attempts": 1, "mode": "standard"},
            ),
        )
    return _clients["bedrock"]


def reset_client() -> None:
    _clients.clear()


# ---------------------------------------------------------------- aliases


def alias_map(region: dict[str, Any]) -> dict[str, str]:
    """word -> item type, restricted to the region's items."""
    items = set(region.get("item_types", []))
    aliases = {item: item for item in items}
    extra = region.get("item_aliases")
    merged = {**DEFAULT_ALIASES, **(extra if isinstance(extra, dict) else {})}
    for word, item in merged.items():
        if isinstance(word, str) and item in items:
            aliases[word.lower()] = item
    return aliases


def _lookup(word: str, aliases: dict[str, str]) -> str | None:
    if word in aliases:
        return aliases[word]
    for suffix in ("es", "s"):  # simple plurals: "kambals", "shawls"
        if word.endswith(suffix) and word[: -len(suffix)] in aliases:
            return aliases[word[: -len(suffix)]]
    return None


def _quantity(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    return NUMBER_WORDS.get(token)


# ---------------------------------------------------------------- fallback


def fallback_parse(text: str, aliases: dict[str, str]) -> list[IntakeItem]:
    """Dictionary + regex. Handles "20 kambal", "kambal 20", "20x blankets"."""
    tokens = re.findall(r"\d+|[a-z]+", text.lower())
    totals: dict[str, int] = {}
    used: set[int] = set()

    def add(item: str, qty: int, *positions: int) -> None:
        if 0 < qty <= MAX_QTY:
            totals[item] = totals.get(item, 0) + qty
            used.update(positions)

    # Pass 1: quantity first, item within the next few words.
    for i, token in enumerate(tokens):
        qty = _quantity(token)
        if qty is None or i in used:
            continue
        for j in range(i + 1, min(len(tokens), i + 2 + MAX_LOOKAHEAD)):
            if j in used or _quantity(tokens[j]) is not None:
                break
            item = _lookup(tokens[j], aliases)
            if item:
                add(item, qty, i, j)
                break
    # Pass 2: item first, digits right after ("kambal 20", "blanket: 5").
    for i, token in enumerate(tokens):
        if i in used:
            continue
        item = _lookup(token, aliases)
        if item and i + 1 < len(tokens) and i + 1 not in used:
            qty = _quantity(tokens[i + 1]) if tokens[i + 1].isdigit() else None
            if qty is not None:
                add(item, qty, i, i + 1)
    return [
        IntakeItem(item_type=k, qty=min(v, MAX_QTY)) for k, v in sorted(totals.items())
    ]


# ---------------------------------------------------------------- model


def _extract_json(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.DOTALL)  # tolerate ```json fences
    if not match:
        raise ValueError("no JSON object in model output")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise TypeError("model output is not an object")
    return data


def validate_model_output(
    data: dict[str, Any], aliases: dict[str, str]
) -> tuple[list[IntakeItem], Confidence]:
    """Strict check. Anything dropped or odd makes the result LOW confidence."""
    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("no items")
    confidence = Confidence.HIGH if data.get("confidence") == "HIGH" else Confidence.LOW
    totals: dict[str, int] = {}
    for entry in raw_items:
        if not isinstance(entry, dict):
            confidence = Confidence.LOW
            continue
        name, qty = entry.get("item_type"), entry.get("qty")
        item = _lookup(name.strip().lower(), aliases) if isinstance(name, str) else None
        valid_qty = type(qty) is int and 0 < qty <= MAX_QTY
        if item is None or not valid_qty:
            confidence = Confidence.LOW
            continue
        totals[item] = totals.get(item, 0) + qty
    if not totals:
        raise ValueError("no valid items")
    items = [
        IntakeItem(item_type=k, qty=min(v, MAX_QTY)) for k, v in sorted(totals.items())
    ]
    return items, confidence


def model_parse(
    bedrock: Any, model_id: str, text: str, aliases: dict[str, str]
) -> tuple[list[IntakeItem], Confidence]:
    allowed = ", ".join(sorted(set(aliases.values())))
    response = bedrock.converse(
        modelId=model_id,
        system=[{"text": SYSTEM_PROMPT.replace("{items}", allowed)}],
        messages=[{"role": "user", "content": [{"text": text}]}],
        inferenceConfig={"maxTokens": 300, "temperature": 0},
    )
    blocks = response["output"]["message"]["content"]
    output = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    return validate_model_output(_extract_json(output), aliases)


# ---------------------------------------------------------------- entry point


def parse_intake(
    client: Any,
    settings: Settings,
    point_id: str,
    text: str,
    bedrock: Any = None,
) -> IntakePreview:
    point = get_site(client, settings, point_id, SiteType.POINT)
    region = get_region(client, settings, point["region_id"])
    aliases = alias_map(region)
    if settings.bedrock_model_id:
        try:
            model = bedrock or get_bedrock_client(settings)
            items, confidence = model_parse(
                model, settings.bedrock_model_id, text, aliases
            )
            return IntakePreview(items=items, confidence=confidence)
        except Exception:  # noqa: BLE001 - any model problem -> safe fallback, never a 500
            logger.warning("Intake model unavailable or invalid; using fallback")
    return IntakePreview(items=fallback_parse(text, aliases), confidence=Confidence.LOW)
