"""Input loading and result merging helpers for the eligibility checker."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable


IDENTIFIER_FIELDS = (
    "asin", "productasin", "product_asin", "upc", "productupc", "product_upc",
    "ean", "gtin", "isbn", "value", "search_key", "identifier", "title",
)
CONTAINER_FIELDS = ("values", "search_keys", "data", "products", "results")


def unique_values(values: Iterable[Any]) -> list[str]:
    return list(dict.fromkeys(
        str(value).strip() for value in values
        if value is not None and str(value).strip()
    ))


def load_product_values(path: str | Path) -> list[str]:
    source = Path(path)
    if source.suffix.lower() == ".json":
        return unique_values(_extract_json(json.loads(source.read_text(encoding="utf-8-sig"))))
    if source.suffix.lower() == ".csv":
        with source.open(newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.reader(handle))
        if not rows:
            return []
        header = [cell.strip().lower().replace(" ", "_") for cell in rows[0]]
        index = next((header.index(field) for field in IDENTIFIER_FIELDS if field in header), 0)
        start = 1 if any(field in header for field in IDENTIFIER_FIELDS) else 0
        return unique_values(row[index] for row in rows[start:] if len(row) > index)
    return unique_values(source.read_text(encoding="utf-8-sig").splitlines())


def _extract_json(value: Any) -> list[Any]:
    if isinstance(value, list):
        found: list[Any] = []
        for item in value:
            found.extend(_extract_json(item))
        return found
    if not isinstance(value, dict):
        return [value]

    lowered = {str(key).lower(): item for key, item in value.items()}
    for field in IDENTIFIER_FIELDS:
        if field in lowered and not isinstance(lowered[field], (dict, list)):
            return [lowered[field]]
    for field in CONTAINER_FIELDS:
        if field in lowered:
            container = lowered[field]
            if field == "results" and isinstance(container, dict):
                return list(container.keys())
            return _extract_json(container)

    # Legacy resultData.json stores each original input as a top-level key.
    if value and all(isinstance(item, (list, dict)) for item in value.values()):
        return list(value.keys())
    return []


def empty_outcome(*, unit: str) -> dict[str, Any]:
    return {
        "results": {},
        "skipped": [],
        "summary": {"total": 0, "checked": 0, "ungated": 0, "gated": 0,
                    "skipped": 0, "errors": 0},
        "unit": unit,
    }


def merge_outcome(target: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    results = target.setdefault("results", {})
    for source, items in (incoming.get("results") or {}).items():
        results.setdefault(source, []).extend(items or [])
    target.setdefault("skipped", []).extend(incoming.get("skipped") or [])

    summary = target.setdefault("summary", {})
    batch_summary = incoming.get("summary") or {}
    for key in ("total", "checked", "ungated", "gated", "skipped", "errors"):
        summary[key] = int(summary.get(key, 0)) + int(batch_summary.get(key, 0))
    return target
