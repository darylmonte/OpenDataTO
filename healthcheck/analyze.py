"""Freshness and metadata checks for CKAN datasets.

Every dataset gets one status:

    behind       has a fixed schedule (Daily ... Annually) and is past its window
    on_schedule  has a fixed schedule and is inside its window
    stale        no fixed schedule ("As available") and no refresh in over a year
    recent       no fixed schedule and refreshed within a year
    frozen       marked as never refreshed ("Will not be Refreshed")
    external     a live feed served from another system, so the catalogue date says little
    unknown      no refresh date at all
    retired      flagged as retired by the portal
"""
from __future__ import annotations

import datetime as dt
import re
import statistics
from collections import defaultdict

STATUSES = {
    "behind": "Behind schedule",
    "stale": "No update in over a year",
    "on_schedule": "On schedule",
    "recent": "Updated within a year",
    "frozen": "Not refreshed by design",
    "external": "Live feed (not checked)",
    "unknown": "No refresh date",
    "retired": "Retired",
}
PROBLEM_STATUSES = ("behind", "stale")
OPEN_FORMATS = {"CSV", "JSON", "GEOJSON", "XML", "GPKG", "SHP", "KML", "PARQUET", "GTFS"}

METADATA_CHECKS = [
    ("description", "Has a description of at least 50 characters"),
    ("topics", "Tagged with at least one topic"),
    ("refresh_rate", "States how often it is refreshed"),
    ("owner", "Names an owning division"),
    ("contact", "Lists a contact email"),
    ("published", "Has a publish date"),
    ("open_format", "Offers an open, machine-readable format (CSV, JSON, GeoJSON, XML, ...)"),
    ("api", "Can be queried through the CKAN datastore API"),
]


def parse_time(value) -> dt.datetime | None:
    """Parse CKAN timestamps such as '2026-10-29 13:49:24.64925' or '2026-10-29T13:49:24'."""
    if not value:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?", str(value).strip())
    if not m:
        return None
    y, mo, d, h, mi, s = m.groups()
    try:
        return dt.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0), tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def truthy(value) -> bool:
    return value is True or str(value).strip().lower() in {"true", "1", "yes"}


def field(pkg: dict, cfg: dict, key: str):
    name = cfg["fields"].get(key, key)
    if isinstance(name, list):
        for n in name:
            if pkg.get(n):
                return pkg.get(n)
        return None
    return pkg.get(name)


def classify(pkg: dict, cfg: dict, now: dt.datetime) -> tuple[str, int | None, int | None]:
    """Return (status, age in days, allowed window in days)."""
    if truthy(field(pkg, cfg, "retired")):
        last = parse_time(field(pkg, cfg, "last_refreshed"))
        return "retired", ((now - last).days if last else None), None
    rate = str(field(pkg, cfg, "refresh_rate") or "").strip()
    last = parse_time(field(pkg, cfg, "last_refreshed"))
    if last is None and cfg["fields"].get("fallback_last_refreshed"):
        last = parse_time(pkg.get(cfg["fields"]["fallback_last_refreshed"]))
    age = (now - last).days if last else None
    if rate in cfg.get("external_rates", []):
        return "external", age, None
    if rate in cfg.get("frozen_rates", []):
        return "frozen", age, None
    if age is None:
        return "unknown", None, None
    window = cfg["windows_days"].get(rate)
    if window is not None:
        return ("behind" if age > window else "on_schedule"), age, window
    return ("stale" if age > cfg["unscheduled_stale_after_days"] else "recent"), age, None


def formats_of(pkg: dict, cfg: dict) -> set[str]:
    found = {f.upper() for f in as_list(field(pkg, cfg, "formats"))}
    found |= {str(r.get("format") or "").upper() for r in pkg.get("resources", [])}
    return {f for f in found if f}


def metadata_checks(pkg: dict, cfg: dict) -> dict[str, bool]:
    return {
        "description": len(str(pkg.get("notes") or "").strip()) >= 50,
        "topics": bool(as_list(field(pkg, cfg, "topics"))) or bool(pkg.get("tags")),
        "refresh_rate": bool(str(field(pkg, cfg, "refresh_rate") or "").strip()),
        "owner": bool(str(field(pkg, cfg, "division") or "").strip()),
        "contact": bool(field(pkg, cfg, "contact")),
        "published": parse_time(field(pkg, cfg, "published")) is not None,
        "open_format": bool(formats_of(pkg, cfg) & OPEN_FORMATS),
        "api": any(r.get("datastore_active") for r in pkg.get("resources", [])),
    }


def assess(packages: list[dict], cfg: dict, now: dt.datetime, views: dict | None = None) -> list[dict]:
    rows = []
    for pkg in packages:
        status, age, window = classify(pkg, cfg, now)
        checks = metadata_checks(pkg, cfg)
        last = parse_time(field(pkg, cfg, "last_refreshed"))
        rows.append({
            "name": pkg["name"],
            "title": str(pkg.get("title") or pkg["name"]).strip(),
            "url": cfg["dataset_url"].format(name=pkg["name"]),
            "division": str(field(pkg, cfg, "division") or "Not stated").strip(),
            "refresh_rate": str(field(pkg, cfg, "refresh_rate") or "Not stated").strip(),
            "last_refreshed": last.date().isoformat() if last else None,
            "age_days": age,
            "window_days": window,
            "days_late": (age - window) if status == "behind" else None,
            "status": status,
            "status_label": STATUSES[status],
            "views_12m": (views or {}).get(pkg["name"], 0) if views is not None else None,
            "metadata_score": sum(checks.values()),
            "metadata_missing": [k for k, ok in checks.items() if not ok],
        })
    order = list(STATUSES)
    rows.sort(key=lambda r: (order.index(r["status"]), -(r["views_12m"] or 0), r["title"].lower()))
    return rows


def summarize(rows: list[dict], now: dt.datetime) -> dict:
    active = [r for r in rows if r["status"] != "retired"]
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
    scheduled = counts["behind"] + counts["on_schedule"]
    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "date": now.date().isoformat(),
        "listed": len(rows),
        "active": len(active),
        "counts": counts,
        "scheduled": scheduled,
        "pct_on_schedule": round(100 * counts["on_schedule"] / scheduled) if scheduled else None,
        "problems": counts["behind"] + counts["stale"],
        "metadata_avg": round(statistics.mean(r["metadata_score"] for r in active), 1) if active else None,
        "metadata_max": len(METADATA_CHECKS),
        "has_usage": any(r["views_12m"] is not None for r in rows),
    }


def fix_first(rows: list[dict], min_views: int, limit: int = 25) -> list[dict]:
    """Behind-schedule or year-old datasets that people still look at, most viewed first."""
    problems = [r for r in rows if r["status"] in PROBLEM_STATUSES]
    if any(r["views_12m"] is not None for r in problems):
        problems = [r for r in problems if (r["views_12m"] or 0) >= min_views]
        problems.sort(key=lambda r: -(r["views_12m"] or 0))
    else:
        problems.sort(key=lambda r: -(r["age_days"] or 0))
    return problems[:limit]


def by_division(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["status"] != "retired":
            groups[r["division"]].append(r)
    out = []
    for division, items in groups.items():
        scheduled = [r for r in items if r["status"] in ("behind", "on_schedule")]
        on = sum(1 for r in scheduled if r["status"] == "on_schedule")
        out.append({
            "division": division,
            "datasets": len(items),
            "scheduled": len(scheduled),
            "on_schedule": on,
            "behind": len(scheduled) - on,
            "stale": sum(1 for r in items if r["status"] == "stale"),
            "pct_on_schedule": round(100 * on / len(scheduled)) if scheduled else None,
            "metadata_avg": round(statistics.mean(r["metadata_score"] for r in items), 1),
            "views_12m": sum(r["views_12m"] or 0 for r in items),
        })
    out.sort(key=lambda d: (-(d["behind"] + d["stale"]), -d["datasets"], d["division"]))
    return out


def by_refresh_rate(rows: list[dict], cfg: dict) -> list[dict]:
    order = list(cfg["windows_days"]) + cfg.get("external_rates", []) + cfg.get("frozen_rates", [])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["status"] != "retired":
            groups[r["refresh_rate"]].append(r)
    out = []
    for rate, items in groups.items():
        out.append({
            "refresh_rate": rate,
            "window_days": cfg["windows_days"].get(rate),
            "datasets": len(items),
            "on_schedule": sum(1 for r in items if r["status"] in ("on_schedule", "recent")),
            "behind": sum(1 for r in items if r["status"] == "behind"),
            "stale": sum(1 for r in items if r["status"] == "stale"),
            "not_checked": sum(1 for r in items if r["status"] in ("external", "frozen", "unknown")),
        })
    out.sort(key=lambda d: (order.index(d["refresh_rate"]) if d["refresh_rate"] in order else len(order), d["refresh_rate"]))
    return out


def metadata_gaps(rows: list[dict]) -> list[dict]:
    active = [r for r in rows if r["status"] != "retired"]
    return [{
        "check": key,
        "label": label,
        "missing": sum(1 for r in active if key in r["metadata_missing"]),
        "datasets": len(active),
    } for key, label in METADATA_CHECKS]


def update_history(history: list[dict], summary: dict) -> list[dict]:
    """One row per day; a rerun on the same day replaces that day's row."""
    row = {
        "date": summary["date"],
        "active": summary["active"],
        "scheduled": summary["scheduled"],
        "on_schedule": summary["counts"]["on_schedule"],
        "behind": summary["counts"]["behind"],
        "stale": summary["counts"]["stale"],
        "pct_on_schedule": summary["pct_on_schedule"],
        "metadata_avg": summary["metadata_avg"],
    }
    kept = [h for h in history if h.get("date") != row["date"]]
    return sorted(kept + [row], key=lambda h: h["date"])


CHANGE_TEXT = {
    "fell_behind": "fell behind its {rate} schedule",
    "back_on_schedule": "is back on its {rate} schedule",
    "went_stale": "has gone a year without an update",
    "refreshed_after_stale": "was updated after more than a year",
    "new": "was added to the catalogue",
    "retired": "was retired",
}


def detect_changes(previous: list[dict] | None, current: list[dict], date: str) -> list[dict]:
    """Status changes since the last run. With no previous run there are none."""
    if not previous:
        return []
    before = {r["name"]: r for r in previous}
    changes = []
    for r in current:
        old = before.get(r["name"])
        kind = None
        if old is None:
            kind = "new"
        elif old["status"] != r["status"]:
            if r["status"] == "behind":
                kind = "fell_behind"
            elif old["status"] == "behind" and r["status"] == "on_schedule":
                kind = "back_on_schedule"
            elif r["status"] == "stale":
                kind = "went_stale"
            elif old["status"] == "stale" and r["status"] == "recent":
                kind = "refreshed_after_stale"
            elif r["status"] == "retired":
                kind = "retired"
        if kind:
            changes.append({
                "date": date,
                "name": r["name"],
                "title": r["title"],
                "url": r["url"],
                "kind": kind,
                "text": f"{r['title']} {CHANGE_TEXT[kind].format(rate=r['refresh_rate'].lower())}",
            })
    return changes


def merge_changes(old: list[dict], new: list[dict], keep: int = 300) -> list[dict]:
    seen = {(c["date"], c["name"], c["kind"]) for c in new}
    merged = new + [c for c in old if (c["date"], c["name"], c["kind"]) not in seen]
    merged.sort(key=lambda c: c["date"], reverse=True)
    return merged[:keep]
