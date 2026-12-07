"""Run the check: python -m healthcheck --config config.json --out docs"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from . import analyze, report
from .ckan import Ckan, CkanError
from .usage import find_resource, views_by_dataset


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="healthcheck", description=__doc__)
    ap.add_argument("--config", default="config.json", help="portal settings (default: config.json)")
    ap.add_argument("--out", default="docs", help="folder to write the report into (default: docs)")
    ap.add_argument("--cache", help="folder to cache API responses in, for development")
    ap.add_argument("--today", help="pretend today is this date (YYYY-MM-DD), for testing")
    ap.add_argument("--no-usage", action="store_true", help="skip page-view data")
    args = ap.parse_args(argv)

    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    if args.today:
        now = dt.datetime.fromisoformat(args.today).replace(tzinfo=dt.timezone.utc)

    ckan = Ckan(cfg["ckan_api"], cache_dir=args.cache)
    packages = ckan.all_packages()
    print(f"Fetched {len(packages)} datasets from {cfg['portal_name']}")

    views, usage_months = None, []
    if cfg.get("usage") and not args.no_usage:
        try:
            usage_pkg = ckan.action("package_show", id=cfg["usage"]["package"])
            res = find_resource(usage_pkg, cfg["usage"]["pageviews_resource"])
            if res is None:
                raise CkanError("page-view resource not found")
            views, usage_months = views_by_dataset(ckan.datastore_dump(res["id"]), cfg["usage"])
            print(f"Read page views for {len(views)} dataset pages, {usage_months[0]}-{usage_months[-1]}")
        except CkanError as exc:
            print(f"Skipping page views: {exc}", file=sys.stderr)
            views, usage_months = None, []

    rows = analyze.assess(packages, cfg, now, views)
    summary = analyze.summarize(rows, now)
    previous, history, old_changes = report.read_previous(args.out)
    changes = analyze.merge_changes(old_changes, analyze.detect_changes(previous, rows, summary["date"]))
    history = analyze.update_history(history, summary)
    report.write_all(
        args.out, cfg, summary, rows,
        analyze.by_division(rows), analyze.by_refresh_rate(rows, cfg), analyze.metadata_gaps(rows),
        analyze.fix_first(rows, cfg.get("fix_first_min_views", 0)), history, changes, usage_months,
    )
    c = summary["counts"]
    print(f"{summary['active']} active: {c['on_schedule']} on schedule, {c['behind']} behind, {c['stale']} a year old. Report in {args.out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
