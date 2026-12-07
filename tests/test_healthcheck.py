import datetime as dt
import json
import os
import tempfile
import unittest

from healthcheck import analyze, report
from healthcheck.usage import views_by_dataset

HERE = os.path.dirname(__file__)
with open(os.path.join(HERE, "..", "config.json"), encoding="utf-8") as fh:
    CFG = json.load(fh)
NOW = dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc)


def pkg(name, rate="Daily", last="2026-12-06 10:00:00.123", retired=False, **extra):
    p = {
        "id": name, "name": name, "title": name.title(), "refresh_rate": rate, "last_refreshed": last,
        "is_retired": retired, "owner_division": "Division A", "notes": "x" * 60, "topics": ["Water"],
        "owner_email": "a@example.org", "date_published": "2020-01-01", "formats": ["CSV"],
        "resources": [{"datastore_active": True, "format": "CSV"}],
    }
    p.update(extra)
    return p


class ParseTime(unittest.TestCase):
    def test_ckan_formats(self):
        self.assertEqual(analyze.parse_time("2026-10-29 13:49:24.64925").date(), dt.date(2026, 10, 29))
        self.assertEqual(analyze.parse_time("2026-10-29T13:49:24.123456").hour, 13)
        self.assertEqual(analyze.parse_time("2026-10-29").date(), dt.date(2026, 10, 29))
        self.assertIsNone(analyze.parse_time(None))
        self.assertIsNone(analyze.parse_time("not a date"))


class Classify(unittest.TestCase):
    def status(self, **kw):
        return analyze.classify(pkg("x", **kw), CFG, NOW)

    def test_scheduled(self):
        self.assertEqual(self.status(rate="Daily", last="2026-12-01")[0], "on_schedule")   # 6 days
        self.assertEqual(self.status(rate="Daily", last="2026-11-29")[0], "behind")        # 8 days
        self.assertEqual(self.status(rate="Annually", last="2025-11-20")[0], "on_schedule")  # 382 days
        self.assertEqual(self.status(rate="Annually", last="2025-10-01")[0], "behind")       # 432 days

    def test_window_and_age(self):
        status, age, window = self.status(rate="Monthly", last="2026-09-01")
        self.assertEqual((status, age, window), ("behind", 97, 62))

    def test_unscheduled(self):
        self.assertEqual(self.status(rate="As available", last="2026-01-01")[0], "recent")
        self.assertEqual(self.status(rate="As available", last="2019-07-23")[0], "stale")
        self.assertEqual(self.status(rate="", last="2019-07-23")[0], "stale")

    def test_not_judged(self):
        self.assertEqual(self.status(rate="Real-time", last="2019-07-23")[0], "external")
        self.assertEqual(self.status(rate="Will not be Refreshed", last="2015-01-01")[0], "frozen")
        self.assertEqual(self.status(rate="Daily", last=None)[0], "unknown")
        self.assertEqual(self.status(retired=True)[0], "retired")
        self.assertEqual(self.status(retired="true")[0], "retired")


class Metadata(unittest.TestCase):
    def test_full_marks(self):
        self.assertTrue(all(analyze.metadata_checks(pkg("x"), CFG).values()))

    def test_gaps(self):
        p = pkg("x", notes="short", topics=[], owner_email=None, date_published=None, formats=["PDF"],
                resources=[{"datastore_active": False, "format": "PDF"}])
        checks = analyze.metadata_checks(p, CFG)
        self.assertEqual({k for k, ok in checks.items() if not ok}, {"description", "topics", "contact", "published", "open_format", "api"})


class Summaries(unittest.TestCase):
    def setUp(self):
        self.packages = [
            pkg("fresh", rate="Daily", last="2026-12-06"),
            pkg("late", rate="Weekly", last="2026-10-01"),
            pkg("old", rate="As available", last="2019-07-23"),
            pkg("feed", rate="Real-time", last="2019-07-23"),
            pkg("gone", retired=True),
        ]
        self.views = {"late": 900, "old": 4000, "fresh": 10}
        self.rows = analyze.assess(self.packages, CFG, NOW, self.views)

    def test_summary(self):
        s = analyze.summarize(self.rows, NOW)
        self.assertEqual(s["active"], 4)
        self.assertEqual(s["counts"]["behind"], 1)
        self.assertEqual(s["counts"]["stale"], 1)
        self.assertEqual(s["scheduled"], 2)
        self.assertEqual(s["pct_on_schedule"], 50)

    def test_fix_first_ranks_by_views(self):
        first = analyze.fix_first(self.rows, min_views=500)
        self.assertEqual([r["name"] for r in first], ["old", "late"])
        self.assertEqual(analyze.fix_first(self.rows, min_views=1000)[0]["name"], "old")

    def test_late_days(self):
        late = next(r for r in self.rows if r["name"] == "late")
        self.assertEqual(late["days_late"], 67 - 21)

    def test_division(self):
        d = analyze.by_division(self.rows)[0]
        self.assertEqual((d["datasets"], d["scheduled"], d["behind"], d["stale"], d["pct_on_schedule"]), (4, 2, 1, 1, 50))

    def test_history_replaces_same_day(self):
        s = analyze.summarize(self.rows, NOW)
        h = analyze.update_history([{"date": "2026-12-06", "behind": "3"}, {"date": "2026-12-07", "behind": "9"}], s)
        self.assertEqual([x["date"] for x in h], ["2026-12-06", "2026-12-07"])
        self.assertEqual(h[-1]["behind"], 1)


class Changes(unittest.TestCase):
    def test_no_previous_run_means_no_changes(self):
        rows = analyze.assess([pkg("a")], CFG, NOW, None)
        self.assertEqual(analyze.detect_changes(None, rows, "2026-12-07"), [])

    def test_transitions(self):
        before = analyze.assess([pkg("a", last="2026-12-06"), pkg("b", rate="Weekly", last="2026-10-01")], CFG, NOW, None)
        later = NOW + dt.timedelta(days=10)
        after = analyze.assess([pkg("a", last="2026-12-06"), pkg("b", rate="Weekly", last="2026-12-15"), pkg("c")], CFG, later, None)
        kinds = {c["name"]: c["kind"] for c in analyze.detect_changes(before, after, "2026-12-17")}
        self.assertEqual(kinds, {"a": "fell_behind", "b": "back_on_schedule", "c": "new"})

    def test_merge_dedupes(self):
        c = {"date": "2026-12-07", "name": "a", "kind": "new"}
        self.assertEqual(len(analyze.merge_changes([c], [c])), 1)


class Usage(unittest.TestCase):
    def test_last_twelve_months_only(self):
        lines = ["Link Source -Page URL,Views,Month"]
        lines += [f"open.toronto.ca/dataset/trees/,10,{m}" for m in ["202411"] + [f"2025{m:02d}" for m in range(1, 13)]]
        lines += ["open.toronto.ca/dataset/trees/?x=1,5,202512", "open.toronto.ca/catalogue/,99,202512"]
        views, months = views_by_dataset("\n".join(lines), CFG["usage"])
        self.assertEqual(months[0], "202501")
        self.assertEqual(views["trees"], 125)


class Report(unittest.TestCase):
    def test_writes_every_file_and_escapes(self):
        rows = analyze.assess([pkg("a", title="<script>alert(1)</script>"), pkg("b", rate="Weekly", last="2026-10-01")], CFG, NOW, {"b": 600})
        s = analyze.summarize(rows, NOW)
        with tempfile.TemporaryDirectory() as out:
            report.write_all(out, CFG, s, rows, analyze.by_division(rows), analyze.by_refresh_rate(rows, CFG),
                             analyze.metadata_gaps(rows), analyze.fix_first(rows, 500), analyze.update_history([], s), [], ["202512"])
            for f in ["index.html", "feed.xml", "data/health.json", "data/datasets.csv", "data/divisions.csv", "data/history.csv", "data/changes.json"]:
                self.assertTrue(os.path.exists(os.path.join(out, f)), f)
            with open(os.path.join(out, "index.html"), encoding="utf-8") as fh:
                page = fh.read()
            self.assertNotIn("<script>alert(1)</script>", page)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
            previous, history, changes = report.read_previous(out)
            self.assertEqual(len(previous), 2)
            self.assertEqual(history[0]["date"], "2026-12-07")

    def test_page_has_a_tab_for_every_section(self):
        rows = analyze.assess([pkg("a", owner_division="Parks & Recreation"), pkg("b", rate="Weekly", last="2026-10-01")], CFG, NOW, {"b": 600})
        s = analyze.summarize(rows, NOW)
        page = report.render_html(CFG, s, rows, analyze.by_division(rows), analyze.by_refresh_rate(rows, CFG),
                                  analyze.metadata_gaps(rows), analyze.fix_first(rows, 500), analyze.update_history([], s), [], ["202512"])
        for tab in ["overview", "fix-first", "divisions", "schedules", "metadata", "datasets", "about"]:
            self.assertIn(f'<a href="#{tab}"', page)
            self.assertIn(f'<section class="panel" id="{tab}"', page)
        self.assertIn('href="#datasets?division=Parks%20%26%20Recreation"', page)
        self.assertEqual(page.count("<h1"), 1)
        facts = json.loads(page.split('<script type="application/json" id="rc-facts">')[1].split("</script>")[0])
        self.assertTrue(facts[0]["text"].startswith("2 datasets checked on"))
        self.assertEqual(facts[-1]["href"], "feed.xml")


if __name__ == "__main__":
    unittest.main()
