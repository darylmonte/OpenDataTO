"""Dataset page views from a portal's own usage dataset (optional)."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter


def find_resource(package: dict, name: str) -> dict | None:
    for res in package.get("resources", []):
        if res.get("name") == name and res.get("datastore_active"):
            return res
    return None


def views_by_dataset(csv_text: str, cfg: dict) -> tuple[Counter, list[str]]:
    """Views per dataset name over the last 12 months in the file, and those months."""
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    month_col, url_col, views_col = cfg["month_column"], cfg["url_column"], cfg["views_column"]
    months = sorted({str(r[month_col]) for r in rows if r.get(month_col)})
    window = set(months[-12:])
    pattern = re.compile(cfg["dataset_url_pattern"])
    views: Counter = Counter()
    for r in rows:
        if str(r.get(month_col)) not in window:
            continue
        m = pattern.match(r.get(url_col) or "")
        if m:
            try:
                views[m.group(1)] += int(float(r.get(views_col) or 0))
            except ValueError:
                continue
    return views, sorted(window)
