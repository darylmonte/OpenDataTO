"""Write the report: a static HTML page, JSON and CSV files, and an Atom feed of changes."""
from __future__ import annotations

import csv
import datetime as dt
import html
import io
import json
import os

from .analyze import METADATA_CHECKS, STATUSES

E = html.escape
BAR_ORDER = ["behind", "stale", "on_schedule", "recent", "external", "frozen", "unknown"]


def fmt_int(n) -> str:
    return "—" if n is None else f"{int(n):,}"


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "—"
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day} {d:%b %Y}"


def pill(status: str) -> str:
    return f'<span class="pill s-{status}"><span class="dot" aria-hidden="true"></span>{E(STATUSES[status])}</span>'


def link(url: str, text: str) -> str:
    if url.startswith(("https://", "http://")):
        return f'<a href="{E(url)}">{E(text)}</a>'
    return E(text)


def th(label: str, key: str, num: bool = False) -> str:
    cls = ' class="num"' if num else ""
    return f'<th{cls} scope="col" data-key="{key}"><button type="button">{E(label)}</button></th>'


def status_bar(summary: dict) -> str:
    counts = summary["counts"]
    total = sum(counts[s] for s in BAR_ORDER) or 1
    segs, legend = [], []
    for s in BAR_ORDER:
        n = counts[s]
        if not n:
            continue
        segs.append(f'<span class="seg s-{s}" style="flex-grow:{n}" title="{E(STATUSES[s])}: {n}"></span>')
        legend.append(f'<li><span class="sw s-{s}" aria-hidden="true"></span>{E(STATUSES[s])} <b>{fmt_int(n)}</b> <span class="muted">({round(100 * n / total)}%)</span></li>')
    return (f'<div class="segbar" role="img" aria-label="Status of {fmt_int(total)} active datasets">{"".join(segs)}</div>'
            f'<ul class="legend">{"".join(legend)}</ul>')


def trend(history: list[dict]) -> str:
    pts = [h for h in history if h.get("behind") not in (None, "")]
    if len(pts) < 2:
        return '<p class="muted">The trend line appears once the check has run on two or more days. It runs once a day.</p>'
    vals = [int(h["behind"]) + int(h["stale"]) for h in pts]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    w, h = 600, 120
    coords = " ".join(f"{i * w / (len(vals) - 1):.1f},{h - 8 - (v - lo) * (h - 16) / span:.1f}" for i, v in enumerate(vals))
    return (f'<figure class="trend"><svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" '
            f'aria-label="Datasets behind schedule or a year old, from {E(fmt_date(pts[0]["date"]))} ({vals[0]}) to {E(fmt_date(pts[-1]["date"]))} ({vals[-1]})">'
            f'<polyline points="{coords}" fill="none" vector-effect="non-scaling-stroke" /></svg>'
            f'<figcaption><span>{E(fmt_date(pts[0]["date"]))}: <b>{vals[0]}</b></span><span>{E(fmt_date(pts[-1]["date"]))}: <b>{vals[-1]}</b></span></figcaption></figure>')


def fix_first_table(rows: list[dict], has_usage: bool, min_views: int) -> str:
    if not rows:
        return '<p class="muted">Nothing to fix first: no dataset that people use is behind schedule or a year old.</p>'
    body = []
    for r in rows:
        late = f'{fmt_int(r["days_late"])} days late' if r["status"] == "behind" else f'{fmt_int(r["age_days"])} days old'
        views = f'<td class="num">{fmt_int(r["views_12m"])}</td>' if has_usage else ""
        body.append(f'<tr><td>{link(r["url"], r["title"])}</td><td>{E(r["division"])}</td><td>{E(r["refresh_rate"])}</td>'
                    f'<td>{E(fmt_date(r["last_refreshed"]))}</td><td>{pill(r["status"])} <span class="muted nowrap">{late}</span></td>{views}</tr>')
    views_th = '<th class="num" scope="col">Page views, 12 mo</th>' if has_usage else ""
    note = (f"Datasets behind their schedule or a year old with at least {min_views:,} dataset page views in the last 12 months, most viewed first."
            if has_usage else "Datasets behind their schedule or a year old, oldest first.")
    return (f'<p class="sub">{E(note)}</p><div class="tablewrap"><table><thead><tr><th scope="col">Dataset</th><th scope="col">Owner</th>'
            f'<th scope="col">Stated refresh</th><th scope="col">Last refreshed</th><th scope="col">Status</th>{views_th}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def changes_list(changes: list[dict]) -> str:
    if not changes:
        return '<p class="muted">Changes appear here from the second daily run on: datasets that fall behind, catch up, go a year without an update, or are added or retired.</p>'
    items = "".join(f'<li><time datetime="{E(c["date"])}">{E(fmt_date(c["date"]))}</time> {link(c["url"], c["text"])}</li>' for c in changes[:20])
    return f'<ul class="changes">{items}</ul>'


def rate_table(rates: list[dict]) -> str:
    body = "".join(
        f'<tr><td>{E(r["refresh_rate"])}</td><td class="num">{"—" if r["window_days"] is None else fmt_int(r["window_days"])}</td>'
        f'<td class="num">{fmt_int(r["datasets"])}</td><td class="num">{fmt_int(r["on_schedule"])}</td><td class="num">{fmt_int(r["behind"])}</td>'
        f'<td class="num">{fmt_int(r["stale"])}</td><td class="num">{fmt_int(r["not_checked"])}</td></tr>' for r in rates)
    return ('<div class="tablewrap"><table><thead><tr><th scope="col">Stated refresh</th><th class="num" scope="col">Allowed days</th>'
            '<th class="num" scope="col">Active datasets</th><th class="num" scope="col">Current</th><th class="num" scope="col">Behind</th>'
            '<th class="num" scope="col">Year old</th><th class="num" scope="col">Not checked</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def division_table(divisions: list[dict], has_usage: bool, metadata_max: int) -> str:
    body = []
    for d in divisions:
        pct = "—" if d["pct_on_schedule"] is None else f'{d["pct_on_schedule"]}%'
        views = f'<td class="num" data-v="{d["views_12m"]}">{fmt_int(d["views_12m"])}</td>' if has_usage else ""
        body.append(
            f'<tr><td data-v="{E(d["division"].lower())}">{E(d["division"])}</td><td class="num" data-v="{d["datasets"]}">{fmt_int(d["datasets"])}</td>'
            f'<td class="num" data-v="{-1 if d["pct_on_schedule"] is None else d["pct_on_schedule"]}">{pct} <span class="muted">({d["on_schedule"]} of {d["scheduled"]})</span></td>'
            f'<td class="num" data-v="{d["behind"]}">{fmt_int(d["behind"])}</td><td class="num" data-v="{d["stale"]}">{fmt_int(d["stale"])}</td>'
            f'<td class="num" data-v="{d["metadata_avg"]}">{d["metadata_avg"]}<span class="muted">/{metadata_max}</span></td>{views}</tr>')
    views_th = th("Page views, 12 mo", "views", True) if has_usage else ""
    return ('<div class="tablewrap tall"><table class="sortable"><thead><tr>'
            f'{th("Division", "division")}{th("Active datasets", "datasets", True)}{th("On schedule", "pct", True)}'
            f'{th("Behind", "behind", True)}{th("Year old", "stale", True)}{th("Metadata", "meta", True)}{views_th}'
            f'</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def metadata_meters(gaps: list[dict]) -> str:
    items = []
    for g in gaps:
        pct = round(100 * g["missing"] / g["datasets"]) if g["datasets"] else 0
        items.append(f'<li><div class="meter-label"><span>{E(g["label"])}</span><span class="muted nowrap">{fmt_int(g["missing"])} of {fmt_int(g["datasets"])} missing</span></div>'
                     f'<div class="meter" role="img" aria-label="{pct}% missing"><span style="width:{pct}%"></span></div></li>')
    return f'<ul class="meters">{"".join(items)}</ul>'


def all_table(rows: list[dict], has_usage: bool, metadata_max: int) -> str:
    body = []
    for r in rows:
        missing = ", ".join(dict(METADATA_CHECKS)[k].split(" (")[0].lower() for k in r["metadata_missing"])
        meta_title = f' title="Missing: {E(missing)}"' if missing else ""
        views = f'<td class="num" data-v="{r["views_12m"] or 0}">{fmt_int(r["views_12m"])}</td>' if has_usage else ""
        body.append(
            f'<tr data-status="{r["status"]}" data-division="{E(r["division"])}">'
            f'<td data-v="{list(STATUSES).index(r["status"])}">{pill(r["status"])}</td>'
            f'<td data-v="{E(r["title"].lower())}">{link(r["url"], r["title"])}</td>'
            f'<td data-v="{E(r["division"].lower())}">{E(r["division"])}</td>'
            f'<td data-v="{E(r["refresh_rate"].lower())}">{E(r["refresh_rate"])}</td>'
            f'<td data-v="{r["last_refreshed"] or ""}" class="nowrap">{E(fmt_date(r["last_refreshed"]))}</td>'
            f'<td class="num" data-v="{-1 if r["age_days"] is None else r["age_days"]}">{fmt_int(r["age_days"])}</td>{views}'
            f'<td class="num" data-v="{r["metadata_score"]}"{meta_title}>{r["metadata_score"]}<span class="muted">/{metadata_max}</span></td></tr>')
    divisions = sorted({r["division"] for r in rows})
    status_opts = "".join(f'<option value="{s}">{E(label)}</option>' for s, label in STATUSES.items())
    div_opts = "".join(f'<option value="{E(d)}">{E(d)}</option>' for d in divisions)
    views_th = th("Views, 12 mo", "views", True) if has_usage else ""
    return (
        '<div class="filters" role="search">'
        '<label>Search <input type="search" id="q" placeholder="Dataset name" autocomplete="off"></label>'
        f'<label>Status <select id="fs"><option value="active">All active</option><option value="problems">Behind or year old</option>{status_opts}<option value="all">Everything, retired too</option></select></label>'
        f'<label>Division <select id="fd"><option value="">All divisions</option>{div_opts}</select></label>'
        '<span id="shown" class="muted" aria-live="polite"></span></div>'
        '<div class="tablewrap tall"><table class="sortable" id="all"><thead><tr>'
        f'{th("Status", "status")}{th("Dataset", "title")}{th("Division", "division")}{th("Stated refresh", "rate")}'
        f'{th("Last refreshed", "last")}{th("Days since", "age", True)}{views_th}{th("Metadata", "meta", True)}'
        f'</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def method(cfg: dict, summary: dict, usage_months: list[str]) -> str:
    windows = "".join(f'<li><b>{E(k)}</b>: behind after {v} days</li>' for k, v in cfg["windows_days"].items())
    usage = ""
    if summary["has_usage"] and usage_months:
        usage = (f'<li>Page views come from the portal\'s own usage dataset ({E(cfg["usage"]["package"])}), '
                 f'adding up every URL variant of each dataset page, {E(usage_months[0][:4])}-{E(usage_months[0][4:])} to {E(usage_months[-1][:4])}-{E(usage_months[-1][4:])}.</li>')
    checks = "".join(f"<li>{E(label)}</li>" for _, label in METADATA_CHECKS)
    return (
        '<h3>Freshness rules</h3><p>Each dataset says how often it is refreshed. The check compares that promise with the portal\'s own '
        '"last refreshed" date. A dataset with a fixed schedule is behind once its last refresh is older than:</p>'
        f'<ul class="cols">{windows}</ul>'
        f'<p>Datasets refreshed "as available" have no schedule to miss, so they are flagged only after {cfg["unscheduled_stale_after_days"]} days without a refresh. '
        f'{E(" and ".join(cfg.get("external_rates", [])))} feeds are served from other systems and are not judged on the catalogue date. '
        f'Datasets marked "{E(" / ".join(cfg.get("frozen_rates", [])))}" are not expected to change.</p>'
        f'<h3>Metadata checks</h3><p>Each active dataset gets one point for each of these, out of {len(METADATA_CHECKS)}:</p><ul>{checks}</ul>'
        '<h3>Caveats</h3><ul>'
        '<li>"Last refreshed" is the catalogue\'s timestamp. A dataset can be current at its source while the catalogue date lags, and many datasets carry the date they were moved to the current portal.</li>'
        f'{usage}'
        '<li>The rules are defaults, set in <code>config.json</code>. Change them and the next run uses them.</li></ul>')


CSS = """
:root{--bg:#fbfbfa;--panel:#fff;--fg:#1d1d1b;--muted:#5f6368;--line:#e3e3e0;--accent:#1f5fbf;--track:#ececea;
--behind:#c4320a;--stale:#b54708;--on_schedule:#2e7d32;--recent:#4f8fd6;--external:#8b95a5;--frozen:#b9c0ca;--unknown:#dcdfe4;--retired:#dcdfe4}
@media (prefers-color-scheme:dark){:root{--bg:#141414;--panel:#1c1c1c;--fg:#ececec;--muted:#a3a3a3;--line:#333;--accent:#7fb0ff;--track:#2c2c2c;
--behind:#f97066;--stale:#f5a524;--on_schedule:#5cb85f;--recent:#6aa6ec;--external:#7d8696;--frozen:#5b6270;--unknown:#454a52;--retired:#454a52}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:30px;line-height:1.2;margin:0 0 8px;letter-spacing:-.01em}
h2{font-size:19px;margin:0 0 4px}
h3{font-size:15px;margin:20px 0 4px}
a{color:var(--accent)}
.lede{font-size:17px;max-width:75ch;margin:0 0 8px}
.meta,.muted{color:var(--muted)}
.meta{font-size:13px;margin:0 0 28px}
.nowrap{white-space:nowrap}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:12px;margin:0 0 24px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px;min-width:0}
.kpi .label{font-size:13px;color:var(--muted);margin:0}
.kpi .value{font-size:30px;line-height:1.15;margin:4px 0 2px;font-weight:600;font-variant-numeric:tabular-nums}
.kpi .note{font-size:13px;color:var(--muted);margin:0}
section.card{margin:0 0 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:20px;margin:0 0 20px}
.grid section.card{margin:0}
.sub{font-size:13px;color:var(--muted);margin:0 0 12px;max-width:85ch}
.segbar{display:flex;gap:2px;height:22px;margin:12px 0 10px;border-radius:4px;overflow:hidden}
.seg{min-width:3px}
.legend{list-style:none;padding:0;margin:0;display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px}
.legend li{display:flex;align-items:center;gap:6px}
.sw,.dot{display:inline-block;width:10px;height:10px;border-radius:2px;flex:none}
.dot{border-radius:50%}
.s-behind{--c:var(--behind)}.s-stale{--c:var(--stale)}.s-on_schedule{--c:var(--on_schedule)}.s-recent{--c:var(--recent)}
.s-external{--c:var(--external)}.s-frozen{--c:var(--frozen)}.s-unknown{--c:var(--unknown)}.s-retired{--c:var(--retired)}
.seg,.sw,.dot{background:var(--c)}
.pill{display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
.tablewrap{overflow:auto;border:1px solid var(--line);border-radius:8px}
.tablewrap.tall{max-height:560px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
thead th{position:sticky;top:0;background:var(--panel);z-index:1;font-weight:600;color:var(--muted)}
th.num,td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tbody tr:last-child td{border-bottom:0}
th button{all:unset;cursor:pointer}
th button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
th[aria-sort=ascending] button::after{content:" \\2191"}
th[aria-sort=descending] button::after{content:" \\2193"}
.filters{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:end;margin:0 0 12px;font-size:13px}
.filters label{display:flex;flex-direction:column;gap:4px;color:var(--muted)}
.filters input,.filters select{font:inherit;color:var(--fg);background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:6px 8px;min-width:180px}
.meters{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:10px;font-size:13px}
.meter-label{display:flex;justify-content:space-between;gap:12px;margin:0 0 4px}
.meter{height:8px;background:var(--track);border-radius:0 4px 4px 0;overflow:hidden}
.meter span{display:block;height:100%;background:var(--muted);border-radius:0 4px 4px 0}
.trend{margin:8px 0 0}
.trend svg{width:100%;height:120px;display:block}
.trend polyline{stroke:var(--behind);stroke-width:2;stroke-linejoin:round}
.trend figcaption{display:flex;justify-content:space-between;font-size:13px;color:var(--muted)}
.changes{list-style:none;padding:0;margin:0;font-size:14px;max-height:420px;overflow:auto}
.changes li{padding:6px 0;border-bottom:1px solid var(--line)}
.changes time{color:var(--muted);margin-right:8px;font-variant-numeric:tabular-nums}
ul.cols{columns:2;max-width:520px}
footer{font-size:13px;color:var(--muted);margin-top:28px;border-top:1px solid var(--line);padding-top:16px}
footer p{margin:0 0 6px}
@media print{.filters{display:none}.tablewrap.tall{max-height:none;overflow:visible}}
"""

JS = """
(function(){
  function val(td){var v=td.getAttribute('data-v');return v===null?td.textContent.trim().toLowerCase():v;}
  document.querySelectorAll('table.sortable').forEach(function(table){
    var heads=table.querySelectorAll('thead th');
    heads.forEach(function(th,i){
      var b=th.querySelector('button'); if(!b) return;
      b.addEventListener('click',function(){
        var asc=th.getAttribute('aria-sort')!=='ascending';
        heads.forEach(function(h){h.removeAttribute('aria-sort');});
        th.setAttribute('aria-sort',asc?'ascending':'descending');
        var num=th.classList.contains('num'), body=table.tBodies[0];
        var rows=Array.prototype.slice.call(body.rows);
        rows.sort(function(a,b){
          var x=val(a.cells[i]), y=val(b.cells[i]);
          if(num){x=parseFloat(x)||0;y=parseFloat(y)||0;return asc?x-y:y-x;}
          return asc?x.localeCompare(y):y.localeCompare(x);
        });
        rows.forEach(function(r){body.appendChild(r);});
      });
    });
  });
  var q=document.getElementById('q'), fs=document.getElementById('fs'), fd=document.getElementById('fd'), shown=document.getElementById('shown');
  var all=document.getElementById('all'); if(!all) return;
  function apply(){
    var text=q.value.trim().toLowerCase(), s=fs.value, d=fd.value, n=0;
    Array.prototype.forEach.call(all.tBodies[0].rows,function(r){
      var st=r.getAttribute('data-status');
      var okS = s==='all' || (s==='active' && st!=='retired') || (s==='problems' && (st==='behind'||st==='stale')) || s===st;
      var okD = !d || r.getAttribute('data-division')===d;
      var okQ = !text || r.cells[1].textContent.toLowerCase().indexOf(text)>=0;
      var show=okS&&okD&&okQ; r.hidden=!show; if(show) n++;
    });
    shown.textContent=n+' shown';
  }
  [q,fs,fd].forEach(function(el){el.addEventListener('input',apply);});
  apply();
})();
"""


def render_html(cfg, summary, rows, divisions, rates, gaps, first, history, changes, usage_months) -> str:
    c = summary["counts"]
    has_usage = summary["has_usage"]
    pct = "—" if summary["pct_on_schedule"] is None else f'{summary["pct_on_schedule"]}%'
    lede = (f'Of {fmt_int(summary["active"])} active datasets, <b>{fmt_int(c["behind"])}</b> are behind the refresh schedule they advertise '
            f'and <b>{fmt_int(c["stale"])}</b> more, with no fixed schedule, have gone over a year without a refresh.')
    if has_usage and first:
        lede += f' {fmt_int(len(first))} of them still drew at least {cfg["fix_first_min_views"]:,} page views in the last year.'
    links = [f'<a href="data/health.json">health.json</a>', f'<a href="data/datasets.csv">datasets.csv</a>',
             f'<a href="data/divisions.csv">divisions.csv</a>', f'<a href="data/history.csv">history.csv</a>', f'<a href="feed.xml">Atom feed of changes</a>']
    source = f' Source code: {link(cfg["repo_url"], cfg["repo_url"])}.' if cfg.get("repo_url") else ""
    usage_kpi = ""
    if has_usage:
        problem_views = sum(r["views_12m"] or 0 for r in rows if r["status"] in ("behind", "stale"))
        usage_kpi = (f'<div class="card kpi"><p class="label">Page views on those datasets, last 12 months</p>'
                     f'<p class="value">{fmt_int(problem_views)}</p><p class="note">people still looking at out-of-date data</p></div>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(cfg["report_title"])}</title>
<meta name="description" content="Which datasets on {E(cfg["portal_name"])} are behind the refresh schedule they advertise, checked daily.">
<link rel="alternate" type="application/atom+xml" title="{E(cfg["report_title"])}: changes" href="feed.xml">
<style>{CSS}</style>
</head>
<body>
<main>
<header>
<h1>{E(cfg["report_title"])}</h1>
<p class="lede">{lede}</p>
<p class="meta">Checked {E(fmt_date(summary["date"]))} · {fmt_int(summary["listed"])} datasets listed on <a href="{E(cfg["portal_url"])}">{E(cfg["portal_name"])}</a> · updated daily · independent project, not produced or endorsed by the City</p>
</header>

<div class="kpis">
<div class="card kpi"><p class="label">Active datasets</p><p class="value">{fmt_int(summary["active"])}</p><p class="note">{fmt_int(c["retired"])} more are retired</p></div>
<div class="card kpi"><p class="label">On schedule</p><p class="value">{pct}</p><p class="note">{fmt_int(c["on_schedule"])} of {fmt_int(summary["scheduled"])} with a fixed schedule</p></div>
<div class="card kpi"><p class="label">Behind schedule</p><p class="value">{fmt_int(c["behind"])}</p><p class="note">past the window their schedule allows</p></div>
<div class="card kpi"><p class="label">No update in over a year</p><p class="value">{fmt_int(c["stale"])}</p><p class="note">refreshed "as available"</p></div>
{usage_kpi}
<div class="card kpi"><p class="label">Average metadata score</p><p class="value">{summary["metadata_avg"]}<span class="muted" style="font-size:18px">/{summary["metadata_max"]}</span></p><p class="note">description, contact, open format, API…</p></div>
</div>

<section class="card" id="status"><h2>Status of every active dataset</h2>
<p class="sub">Grey segments are not judged: live feeds served from other systems, and datasets not meant to change.</p>
{status_bar(summary)}</section>

<section class="card" id="fix-first"><h2>Fix first</h2>{fix_first_table(first, has_usage, cfg["fix_first_min_views"])}</section>

<div class="grid">
<section class="card" id="changes"><h2>Recent changes</h2><p class="sub">Subscribe with the <a href="feed.xml">Atom feed</a> to hear when a dataset falls behind or catches up.</p>{changes_list(changes)}</section>
<section class="card" id="trend"><h2>Behind schedule or a year old, over time</h2>{trend(history)}</section>
</div>

<section class="card" id="schedules"><h2>By stated schedule</h2><p class="sub">How each promised refresh rate is holding up. "Current" counts datasets on schedule, plus "as available" ones refreshed within a year.</p>{rate_table(rates)}</section>

<section class="card" id="divisions"><h2>By division</h2><p class="sub">Click a column to sort. On schedule counts only datasets with a fixed schedule.</p>{division_table(divisions, has_usage, summary["metadata_max"])}</section>

<section class="card" id="metadata"><h2>Metadata gaps</h2><p class="sub">Active datasets missing each piece of metadata that helps people find and use them.</p>{metadata_meters(gaps)}</section>

<section class="card" id="datasets"><h2>Every dataset</h2><p class="sub">Search, filter and sort. Point at a metadata score to see what is missing.</p>{all_table(rows, has_usage, summary["metadata_max"])}</section>

<section class="card" id="method"><h2>How it works</h2>{method(cfg, summary, usage_months)}</section>

<footer>
<p>Download the data: {" · ".join(links)}.{source}</p>
<p>{E(cfg["licence_note"])} This is an independent project and is not produced, endorsed or maintained by the City of Toronto.</p>
<p>Generated {E(summary["generated_at"][:16].replace("T", " "))} UTC.</p>
</footer>
</main>
<script>{JS}</script>
</body>
</html>
"""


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
