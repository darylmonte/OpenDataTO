"""Write the report: a static HTML page, JSON and CSV files, and an Atom feed of changes."""
from __future__ import annotations

import csv
import html
import io
import json
import os

from .page import render_html

E = html.escape


def to_csv(rows: list[dict], fields: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: (";".join(v) if isinstance(v, list) else v) for k, v in r.items()})
    return buf.getvalue()


def atom_feed(cfg: dict, changes: list[dict], generated_at: str) -> str:
    base = cfg.get("site_url") or ""
    feed_id = (base.rstrip("/") + "/feed.xml") if base else "urn:open-data-health-check:" + cfg["portal_name"].lower().replace(" ", "-")
    entries = []
    for c in changes[:100]:
        eid = f'{feed_id}#{c["date"]}-{c["kind"]}-{c["name"]}'
        entries.append(f"""<entry><id>{E(eid)}</id><title>{E(c["text"])}</title><updated>{E(c["date"])}T00:00:00Z</updated>
<link href="{E(c["url"])}"/><summary>{E(c["text"])} ({E(c["date"])})</summary></entry>""")
    self_link = f'<link rel="self" href="{E(feed_id)}"/>' if base else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>{E(cfg["report_title"])}: changes</title><id>{E(feed_id)}</id>
<updated>{E(generated_at)}Z</updated>{self_link}<author><name>Open Data Health Check</name></author>
{"".join(entries)}
</feed>
"""


DATASET_FIELDS = ["name", "title", "url", "division", "refresh_rate", "last_refreshed", "age_days", "window_days", "days_late",
                  "status", "status_label", "views_12m", "metadata_score", "metadata_missing"]
DIVISION_FIELDS = ["division", "datasets", "scheduled", "on_schedule", "behind", "stale", "pct_on_schedule", "metadata_avg", "views_12m"]
HISTORY_FIELDS = ["date", "active", "scheduled", "on_schedule", "behind", "stale", "pct_on_schedule", "metadata_avg"]


def read_previous(out_dir: str) -> tuple[list[dict] | None, list[dict], list[dict]]:
    data = os.path.join(out_dir, "data")
    previous, history, changes = None, [], []
    try:
        with open(os.path.join(data, "health.json"), encoding="utf-8") as fh:
            previous = json.load(fh).get("datasets")
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(data, "history.csv"), encoding="utf-8") as fh:
            history = list(csv.DictReader(fh))
    except OSError:
        pass
    try:
        with open(os.path.join(data, "changes.json"), encoding="utf-8") as fh:
            changes = json.load(fh)
    except (OSError, ValueError):
        pass
    return previous, history, changes


def write_all(out_dir, cfg, summary, rows, divisions, rates, gaps, first, history, changes, usage_months):
    data = os.path.join(out_dir, "data")
    os.makedirs(data, exist_ok=True)

    def put(path, text):
        with open(os.path.join(out_dir, path), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    payload = {"summary": summary, "usage_months": usage_months, "fix_first": [r["name"] for r in first],
               "refresh_rates": rates, "metadata_gaps": gaps, "divisions": divisions, "datasets": rows}
    put("data/health.json", json.dumps(payload, indent=1, ensure_ascii=False))
    put("data/datasets.csv", to_csv(rows, DATASET_FIELDS))
    put("data/divisions.csv", to_csv(divisions, DIVISION_FIELDS))
    put("data/history.csv", to_csv(history, HISTORY_FIELDS))
    put("data/changes.json", json.dumps(changes, indent=1, ensure_ascii=False))
    put("feed.xml", atom_feed(cfg, changes, summary["generated_at"][:19]))
    put("index.html", render_html(cfg, summary, rows, divisions, rates, gaps, first, history, changes, usage_months))
    put(".nojekyll", "")
