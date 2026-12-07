"""The report page: one static HTML file with tabs, built from the analysis results.

Without JavaScript every tab's content shows one after another, so the page
still reads top to bottom, prints in full and works with any screen reader.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
from collections import Counter, defaultdict
from urllib.parse import quote

from .analyze import METADATA_CHECKS, PROBLEM_STATUSES, STATUSES

E = html.escape
BAR_ORDER = ["behind", "stale", "on_schedule", "recent", "external", "frozen", "unknown"]
CHANGE_STATUS = {"new": "recent", "fell_behind": "behind", "back_on_schedule": "on_schedule",
                 "went_stale": "stale", "refreshed_after_stale": "recent", "retired": "retired"}


# ---------- small helpers ----------

def fmt_int(n) -> str:
    return "—" if n is None else f"{int(n):,}"


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "—"
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day} {d:%b %Y}"


def plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def link(url: str, text: str) -> str:
    if url.startswith(("https://", "http://")):
        return f'<a href="{E(url)}">{E(text)}</a>'
    return E(text)


def tab_href(tab: str, **params) -> str:
    """A link to a tab, with optional filters for the dataset list, already escaped for an attribute."""
    q = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items() if v not in (None, ""))
    return E(f"#{tab}?{q}" if q else f"#{tab}")


def icon(name: str, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<svg{c} aria-hidden="true" focusable="false"><use href="#i-{name}"/></svg>'


def pill(status: str) -> str:
    return f'<span class="pill s-{status}">{icon("st-" + status, "ic")}{E(STATUSES[status])}</span>'


def count(n, dec: int = 0, suffix: str = "") -> str:
    """A number that counts up when its tab opens. The final value is in the HTML for no-JS readers."""
    shown = f"{n:,.{dec}f}{suffix}"
    extra = (f' data-dec="{dec}"' if dec else "") + (f' data-suffix="{E(suffix)}"' if suffix else "")
    return f'<span data-count="{n}"{extra}>{shown}</span>'


def th(label: str, key: str, num: bool = False) -> str:
    cls = ' class="num"' if num else ""
    return f'<th{cls} scope="col" data-key="{key}"><button type="button">{E(label)}</button></th>'


# ---------- icons ----------

STATUS_GLYPHS = {
    "behind": "M8 4.3v4.6M8 11.6v.1",
    "stale": "M8 4.6V8l2.4 1.6",
    "on_schedule": "M4.8 8.3l2.1 2.1 4.3-4.5",
    "recent": "M4.8 8.3l2.1 2.1 4.3-4.5",
    "external": "M3.6 8.3h2l1.3-2.7 1.9 5 1.2-2.3h2.4",
    "frozen": "M6.4 5.4v5.2M9.6 5.4v5.2",
    "unknown": "M6.2 6.3a1.9 1.9 0 1 1 2.6 1.8c-.5.2-.8.6-.8 1.1v.3M8 11.7v.1",
    "retired": "M5 8h6",
}

UI_ICONS = {
    "db": "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
    "check": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12.3l2.7 2.7L16 9.5",
    "alert": "M12 3.5l9 16H3zM12 10v4.2M12 17.2v.1",
    "cal": "M4 6h16v14H4zM4 10h16M8 3.5v4M16 3.5v4M9.5 13.5l5 5M14.5 13.5l-5 5",
    "eye": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
    "tag": "M3.5 12.5V4h8.5l9 9-8.5 8.5zM8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
    "trophy": "M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3.2 4M16 6h3a3 3 0 0 1-3.2 4M12 13v4M8.5 20.5h7M10 17h4v3.5h-4z",
    "search": "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
    "arrow": "M5 12h14M13 6l6 6-6 6",
    "download": "M12 4v11M7 10l5 5 5-5M5 20h14",
    "rss": "M5 5a14 14 0 0 1 14 14M5 11a8 8 0 0 1 8 8M6 18.5v.1",
    "code": "M8.5 8L4.5 12l4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13",
}


def symbols() -> str:
    out = []
    for s, d in STATUS_GLYPHS.items():
        out.append(f'<symbol id="i-st-{s}" viewBox="0 0 16 16"><circle cx="8" cy="8" r="8" fill="currentColor"/>'
                   f'<path d="{d}" fill="none" style="stroke:var(--g,#fff)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></symbol>')
    for name, d in UI_ICONS.items():
        out.append(f'<symbol id="i-{name}" viewBox="0 0 24 24"><path d="{d}" fill="none" stroke="currentColor" stroke-width="1.8" '
                   f'stroke-linecap="round" stroke-linejoin="round"/></symbol>')
    return f'<svg width="0" height="0" style="position:absolute" aria-hidden="true">{"".join(out)}</svg>'


LOGO = ('<svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="#0f2a55"/>'
        '<circle cx="16" cy="16" r="9" fill="none" stroke="rgba(255,255,255,.2)" stroke-width="3.2"/>'
        '<path d="M16 7a9 9 0 1 1-8.6 6.3" fill="none" stroke="#4ade80" stroke-width="3.2" stroke-linecap="round"/>'
        '<path d="M12.3 16.2l2.5 2.5 4.9-5" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>')

FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='9' fill='%230f2a55'/%3E"
           "%3Ccircle cx='16' cy='16' r='9' fill='none' stroke='%23ffffff33' stroke-width='3.2'/%3E"
           "%3Cpath d='M16 7a9 9 0 1 1-8.6 6.3' fill='none' stroke='%234ade80' stroke-width='3.2' stroke-linecap='round'/%3E%3C/svg%3E")


# A raccoon that floats in the bottom corner. Click it for a short fact from the day's data.
RACCOON_SVG = (
    '<svg viewBox="0 0 100 118" aria-hidden="true" focusable="false">'
    '<ellipse class="rc-shadow" cx="50" cy="112" rx="24" ry="4"/>'
    '<g class="rc-float">'
    # ringed tail, wagging from its base
    '<g class="rc-tail"><path d="M64 92C82 92 94 80 90 60" fill="none" stroke="#8b919b" stroke-width="13" stroke-linecap="round"/>'
    '<path d="M64 92C82 92 94 80 90 60" fill="none" stroke="#33373f" stroke-width="13" stroke-dasharray="5 6" stroke-dashoffset="-3"/>'
    '<circle cx="90" cy="60" r="6.5" fill="#33373f"/></g>'
    # body, belly, feet
    '<ellipse cx="50" cy="84" rx="22" ry="21" fill="#8b919b"/>'
    '<ellipse cx="50" cy="89" rx="14" ry="13" fill="#dfe2e6"/>'
    '<ellipse cx="39" cy="104" rx="7.5" ry="4" fill="#33373f"/><ellipse cx="61" cy="104" rx="7.5" ry="4" fill="#33373f"/>'
    # clipboard with a green check, held in both paws
    '<rect x="40" y="72" width="20" height="22" rx="2.5" fill="#fff" stroke="#c4c9d0"/>'
    '<rect x="45.5" y="70" width="9" height="4.5" rx="1.5" fill="#5b6472"/>'
    '<path d="M44.5 83.5l3.6 3.6 7.4-7.6" fill="none" stroke="#2e9e68" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
    '<ellipse cx="40" cy="81" rx="4.6" ry="4" fill="#33373f"/><ellipse cx="60" cy="81" rx="4.6" ry="4" fill="#33373f"/>'
    # ears
    '<path d="M27 36L23 13l20 11z" fill="#8b919b"/><path d="M29 31.5l-2.5-14 12 7z" fill="#33373f"/>'
    '<path d="M73 36l4-23-20 11z" fill="#8b919b"/><path d="M71 31.5l2.5-14-12 7z" fill="#33373f"/>'
    # head, brows, muzzle
    '<ellipse cx="50" cy="46" rx="28" ry="23" fill="#9aa0a9"/>'
    '<ellipse cx="37" cy="36" rx="8" ry="4" fill="#f3f4f6"/><ellipse cx="63" cy="36" rx="8" ry="4" fill="#f3f4f6"/>'
    '<ellipse cx="50" cy="57" rx="15" ry="10" fill="#f3f4f6"/>'
    # the bandit mask
    '<path d="M22 46c6-9 20-8 28-1 8-7 22-8 28 1-4 9-18 10-28 4-10 6-24 5-28-4z" fill="#2b2f36"/>'
    # eyes, which blink now and then
    '<g class="rc-eye"><circle cx="38" cy="46" r="4" fill="#fff"/><circle cx="39" cy="46.5" r="2.2" fill="#111"/><circle cx="39.8" cy="45.6" r=".8" fill="#fff"/></g>'
    '<g class="rc-eye"><circle cx="62" cy="46" r="4" fill="#fff"/><circle cx="63" cy="46.5" r="2.2" fill="#111"/><circle cx="63.8" cy="45.6" r=".8" fill="#fff"/></g>'
    # nose, mouth, cheeks
    '<ellipse cx="50" cy="55" rx="3.8" ry="2.7" fill="#2b2f36"/>'
    '<path d="M46 59.5q4 3 8 0" fill="none" stroke="#2b2f36" stroke-width="1.5" stroke-linecap="round"/>'
    '<circle cx="36" cy="58" r="3" fill="#f4a7a3" opacity=".55"/><circle cx="64" cy="58" r="3" fill="#f4a7a3" opacity=".55"/>'
    '</g></svg>'
)


def raccoon_facts(summary: dict, rows: list[dict], divisions: list[dict], rates: list[dict],
                  first: list[dict], changes: list[dict], meta_max: int, has_usage: bool) -> list[dict]:
    """Short, neutral facts the raccoon shares, rebuilt from each day's data. Each is text, plus an optional link."""
    day = dt.date.fromisoformat(summary["date"][:10])
    facts = [{"text": f'{summary["active"]:,} datasets checked on {day.day} {day:%b}.'}]
    today = [c for c in changes if c["date"] == summary["date"]]
    if today:
        facts.append({"text": f'{len(today)} {plural(len(today), "change", "changes")} since the last check.'})
    kin = next((r for r in rows if "raccoon" in r["title"].lower()), None)
    if kin:
        facts.append({"text": "There’s even a dataset about us: ", "link": kin["title"], "href": kin["url"],
                      "post": " (now retired)." if kin["status"] == "retired" else "."})
    kept =[d for d in divisions if d["scheduled"] >= 5 and d["pct_on_schedule"] == 100]
    if kept:
        d = max(kept, key=lambda d: (d["scheduled"], d["datasets"]))
        facts.append({"text": f'{d["division"]}: {d["scheduled"]} of {d["scheduled"]} on schedule.'})
    rate = next((r for r in rates if r["window_days"] and r["datasets"] - r["not_checked"]), None)
    if rate:
        facts.append({"text": f'{rate["refresh_rate"]} datasets: {rate["on_schedule"]} of {rate["datasets"] - rate["not_checked"]} on time.'})
    perfect = sum(1 for r in rows if r["status"] != "retired" and r["metadata_score"] == meta_max)
    if perfect:
        facts.append({"text": f"{perfect:,} datasets score {meta_max} out of {meta_max} on metadata."})
    if has_usage and first:
        facts.append({"text": "Most viewed needing a refresh: ", "link": first[0]["title"], "href": first[0]["url"], "post": "."})
    facts.append({"text": "Want updates? There’s a ", "link": "feed", "href": "feed.xml", "post": "."})
    return facts


def raccoon(facts: list[dict]) -> str:
    data = json.dumps(facts, ensure_ascii=False).replace("</", "<\\/")
    return ('<button id="raccoon" class="raccoon" type="button" aria-label="Raccoon: show a fact" aria-expanded="false" aria-controls="rc-bubble">'
            f'{RACCOON_SVG}</button><div id="rc-bubble" class="rc-bubble" hidden></div><span id="rc-live" class="sr" aria-live="polite"></span>'
            f'<script type="application/json" id="rc-facts">{data}</script>')


# ---------- decorations ----------

def skyline() -> str:
    """A city skyline drawn as a bar chart that rises when the page opens. Purely decorative."""
    seed = 11

    def rnd() -> float:
        nonlocal seed
        seed = (seed * 1103515245 + 12345) % 2**31
        return seed / 2**31

    parts, x, i = [], 0, 0
    while x < 1200:
        w = 14 + int(rnd() * 22)
        h = 16 + int(rnd() * 46)
        if 640 < x < 1010:
            h += 18 + int(rnd() * 42)
        parts.append(f'<rect class="b" x="{x}" y="{160 - h}" width="{w}" height="{h}" rx="1.5" style="--d:{0.012 * i:.3f}s"/>')
        x += w + 3
        i += 1
    tower = ('<g class="b tw" style="--d:.35s"><path d="M840 160L844.5 54h5L854 160z"/><ellipse cx="847" cy="52" rx="13" ry="6"/>'
             '<rect x="845.6" y="4" width="2.8" height="48"/><ellipse cx="847" cy="30" rx="4.5" ry="2.6"/></g>')
    return f'<svg class="skyline" viewBox="0 0 1200 160" preserveAspectRatio="xMidYMax slice" aria-hidden="true">{"".join(parts)}{tower}</svg>'


def ring(pct: int | None) -> str:
    if pct is None:
        return ""
    r = 54
    circ = 2 * math.pi * r
    off = circ * (1 - pct / 100)
    return (f'<div class="ring-wrap"><svg class="ring" viewBox="0 0 128 128" aria-hidden="true">'
            '<defs><linearGradient id="rg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4ade80"/><stop offset="1" stop-color="#22d3ee"/></linearGradient></defs>'
            f'<circle class="ring-track" cx="64" cy="64" r="{r}"/>'
            f'<circle class="ring-arc" cx="64" cy="64" r="{r}" stroke="url(#rg)" transform="rotate(-90 64 64)" '
            f'style="stroke-dasharray:{circ:.1f};stroke-dashoffset:{off:.1f};--c0:{circ:.1f}"/></svg>'
            f'<div class="ring-label">{count(pct, suffix="%")}<small>on schedule</small></div></div>')


# ---------- overview pieces ----------

def kpi(href: str, ic: str, tone: str, label: str, value: str, note: str) -> str:
    cls = f" s-{tone}" if tone else ""
    note_html = f'<span class="note">{E(note)}</span>' if note else ""
    return (f'<a class="card kpi{cls}" href="{href}"><span class="kpi-ic">{icon(ic)}</span>'
            f'<span class="label">{E(label)}</span><span class="value">{value}</span>{note_html}'
            f'{icon("arrow", "go")}</a>')


def status_bar(summary: dict) -> str:
    counts = summary["counts"]
    total = sum(counts[s] for s in BAR_ORDER) or 1
    segs, legend = [], []
    for s in BAR_ORDER:
        n = counts[s]
        if not n:
            continue
        p = round(100 * n / total)
        segs.append(f'<span class="seg s-{s}" style="flex-grow:{n}" data-tip="{E(STATUSES[s])}: {fmt_int(n)} ({p}%)"></span>')
        legend.append(f'<li><a href="{tab_href("datasets", status=s)}"><span class="sw s-{s}" aria-hidden="true"></span>'
                      f'{E(STATUSES[s])} <b>{fmt_int(n)}</b> <span class="muted">{p}%</span></a></li>')
    return (f'<div class="segbar" role="img" aria-label="Status of {fmt_int(total)} active datasets">{"".join(segs)}</div>'
            f'<ul class="legend">{"".join(legend)}</ul>')


def spotlights(rows: list[dict], divisions: list[dict], first: list[dict], has_usage: bool) -> str:
    active = [r for r in rows if r["status"] != "retired"]
    cards = []
    if has_usage and first:
        r = first[0]
        cards.append(("eye", r["status"], "Most viewed, needs a refresh", r["title"], r["url"],
                      f'{fmt_int(r["views_12m"])} page views in 12 months. Last refreshed {fmt_date(r["last_refreshed"])}.'))
    behind = [r for r in active if r["status"] == "behind" and r["days_late"] is not None]
    if behind:
        r = max(behind, key=lambda r: r["days_late"])
        cards.append(("alert", "behind", "Furthest behind schedule", r["title"], r["url"],
                      f'Stated refresh: {r["refresh_rate"]}. Last refreshed {fmt_date(r["last_refreshed"])}.'))
    old = [r for r in active if r["status"] in PROBLEM_STATUSES and r["age_days"] is not None]
    if old:
        r = max(old, key=lambda r: r["age_days"])
        cards.append(("cal", r["status"], "Oldest refresh date", r["title"], r["url"],
                      f'Last refreshed {fmt_date(r["last_refreshed"])}.'))
    kept = [d for d in divisions if d["scheduled"] >= 5 and d["pct_on_schedule"] == 100]
    if kept:
        d = max(kept, key=lambda d: (d["scheduled"], d["datasets"]))
        cards.append(("trophy", "on_schedule", "Fully on schedule", d["division"], tab_href("datasets", division=d["division"]),
                      f'{d["scheduled"]} of {d["scheduled"]} scheduled datasets on schedule.'))
    if not cards:
        return ""
    out = []
    for ic, tone, eyebrow, title, href, text in cards:
        h = href if href.startswith("#") else E(href)
        out.append(f'<a class="card spot s-{tone}" href="{h}"><span class="spot-ic">{icon(ic)}</span>'
                   f'<span class="eyebrow">{E(eyebrow)}</span><span class="spot-title">{E(title)}</span><span class="spot-text">{E(text)}</span></a>')
    return f'<h2 class="row-title">Highlights</h2><div class="spots">{"".join(out)}</div>'


def rank_list(rows: list[dict], has_usage: bool, compact: bool = False) -> str:
    max_views = max((r["views_12m"] or 0 for r in rows), default=0) or 1
    items = []
    for i, r in enumerate(rows, 1):
        late = f'{fmt_int(r["days_late"])} days late' if r["status"] == "behind" else f'{fmt_int(r["age_days"])} days since a refresh'
        views = ""
        if has_usage:
            v = r["views_12m"] or 0
            views = (f'<div class="rk-views" data-tip="{fmt_int(v)} dataset page views, last 12 months">'
                     f'<span class="bar"><span class="grow" style="width:{max(2, round(100 * v / max_views))}%"></span></span>'
                     f'<span class="muted"><b>{fmt_int(v)}</b> views</span></div>')
        items.append(
            f'<li><span class="rk-n">{i}</span><div class="rk-main">{link(r["url"], r["title"])}'
            f'<span class="rk-meta">{E(r["division"])} · {E(r["refresh_rate"])} · last refreshed {E(fmt_date(r["last_refreshed"]))}</span></div>'
            f'<div class="rk-status">{pill(r["status"])}<span class="muted">{late}</span></div>{views}</li>')
    return f'<ol class="rank{" compact" if compact else ""}">{"".join(items)}</ol>'


def changes_list(changes: list[dict], limit: int = 12) -> str:
    if not changes:
        return '<div class="empty">' + icon("cal") + '<p>No changes yet.</p></div>'
    items = "".join(
        f'<li><span class="sw s-{CHANGE_STATUS.get(c["kind"], "unknown")}" aria-hidden="true"></span>'
        f'<time datetime="{E(c["date"])}">{E(fmt_date(c["date"]))}</time> {link(c["url"], c["text"])}</li>' for c in changes[:limit])
    return f'<ul class="changes">{items}</ul>'


def trend(history: list[dict]) -> str:
    pts = [h for h in history if h.get("behind") not in (None, "")]
    if len(pts) < 2:
        return '<p class="muted small">Not enough history yet.</p>'
    vals = [int(h["behind"]) + int(h["stale"]) for h in pts]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    w, h = 600, 120
    xy = [(i * w / (len(vals) - 1), h - 10 - (v - lo) * (h - 20) / span) for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    area = f"0,{h} {line} {w},{h}"
    return (f'<figure class="trend"><svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" '
            f'aria-label="Datasets behind schedule or a year old, from {E(fmt_date(pts[0]["date"]))} ({vals[0]}) to {E(fmt_date(pts[-1]["date"]))} ({vals[-1]})">'
            f'<defs><linearGradient id="tg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--behind)" stop-opacity=".25"/>'
            f'<stop offset="1" stop-color="var(--behind)" stop-opacity="0"/></linearGradient></defs>'
            f'<polygon points="{area}" fill="url(#tg)"/><polyline points="{line}" fill="none" vector-effect="non-scaling-stroke"/></svg>'
            f'<figcaption><span>{E(fmt_date(pts[0]["date"]))}: <b>{vals[0]}</b></span><span>{E(fmt_date(pts[-1]["date"]))}: <b>{vals[-1]}</b></span></figcaption></figure>')


# ---------- other tabs ----------

def mix_bar(counts: Counter) -> str:
    total = sum(counts[s] for s in BAR_ORDER) or 1
    segs = "".join(f'<span class="s-{s}" style="flex-grow:{counts[s]}" data-tip="{E(STATUSES[s])}: {counts[s]}"></span>'
                   for s in BAR_ORDER if counts[s])
    return f'<div class="mix grow" role="img" aria-label="{E(", ".join(f"{STATUSES[s]} {counts[s]}" for s in BAR_ORDER if counts[s]))}">{segs}</div>' if total else ""


def mini_legend(statuses: list[str], labels: dict | None = None) -> str:
    labels = labels or {}
    return '<ul class="legend small">' + "".join(
        f'<li><span class="sw s-{s}" aria-hidden="true"></span>{E(labels.get(s, STATUSES[s]))}</li>' for s in statuses) + "</ul>"


def division_table(divisions: list[dict], rows: list[dict], has_usage: bool, metadata_max: int) -> str:
    mix: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r["status"] != "retired":
            mix[r["division"]][r["status"]] += 1
    body = []
    for d in divisions:
        pct = "—" if d["pct_on_schedule"] is None else f'{d["pct_on_schedule"]}%'
        views = f'<td class="num" data-v="{d["views_12m"]}">{fmt_int(d["views_12m"])}</td>' if has_usage else ""
        body.append(
            f'<tr><td data-v="{E(d["division"].lower())}"><a href="{tab_href("datasets", division=d["division"])}">{E(d["division"])}</a></td>'
            f'<td class="mixcell">{mix_bar(mix[d["division"]])}</td>'
            f'<td class="num" data-v="{d["datasets"]}">{fmt_int(d["datasets"])}</td>'
            f'<td class="num" data-v="{-1 if d["pct_on_schedule"] is None else d["pct_on_schedule"]}">{pct} <span class="muted">({d["on_schedule"]} of {d["scheduled"]})</span></td>'
            f'<td class="num" data-v="{d["behind"]}">{fmt_int(d["behind"])}</td><td class="num" data-v="{d["stale"]}">{fmt_int(d["stale"])}</td>'
            f'<td class="num" data-v="{d["metadata_avg"]}">{d["metadata_avg"]}<span class="muted">/{metadata_max}</span></td>{views}</tr>')
    views_th = th("Page views, 12 mo", "views", True) if has_usage else ""
    return (mini_legend(BAR_ORDER) +
            '<div class="tablewrap tall"><table class="sortable"><thead><tr>'
            f'{th("Division", "division")}<th scope="col">Mix</th>{th("Active", "datasets", True)}{th("On schedule", "pct", True)}'
            f'{th("Behind", "behind", True)}{th("Year old", "stale", True)}{th("Metadata", "meta", True)}{views_th}'
            f'</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def schedule_bars(rates: list[dict]) -> str:
    biggest = max((r["datasets"] for r in rates), default=0) or 1
    items = []
    for r in rates:
        parts = [("on_schedule", "Current", r["on_schedule"]), ("behind", "Behind", r["behind"]),
                 ("stale", "Year old", r["stale"]), ("external", "Not checked", r["not_checked"])]
        segs = "".join(f'<span class="s-{s}" style="flex-grow:{n}" data-tip="{label}: {n}"></span>' for s, label, n in parts if n)
        window = f'behind after {r["window_days"]} days' if r["window_days"] else "no fixed schedule"
        judged = r["datasets"] - r["not_checked"]
        nums = (f'<b>{r["on_schedule"]}</b> of {judged} current' if judged else f'{r["datasets"]} not checked')
        items.append(f'<li><div class="name"><b>{E(r["refresh_rate"])}</b><span>{E(window)}</span></div>'
                     f'<div class="track"><div class="stack grow" style="width:{max(3, round(100 * r["datasets"] / biggest))}%">{segs}</div></div>'
                     f'<div class="nums">{nums}</div></li>')
    return (mini_legend(["on_schedule", "behind", "stale", "external"],
                        {"on_schedule": "Current", "behind": "Behind", "stale": "Year old", "external": "Not checked"}) +
            f'<ul class="sched">{"".join(items)}</ul>')


def rate_table(rates: list[dict]) -> str:
    body = "".join(
        f'<tr><td>{E(r["refresh_rate"])}</td><td class="num">{"—" if r["window_days"] is None else fmt_int(r["window_days"])}</td>'
        f'<td class="num">{fmt_int(r["datasets"])}</td><td class="num">{fmt_int(r["on_schedule"])}</td><td class="num">{fmt_int(r["behind"])}</td>'
        f'<td class="num">{fmt_int(r["stale"])}</td><td class="num">{fmt_int(r["not_checked"])}</td></tr>' for r in rates)
    return ('<div class="tablewrap"><table><thead><tr><th scope="col">Stated refresh</th><th class="num" scope="col">Allowed days</th>'
            '<th class="num" scope="col">Active datasets</th><th class="num" scope="col">Current</th><th class="num" scope="col">Behind</th>'
            '<th class="num" scope="col">Year old</th><th class="num" scope="col">Not checked</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def metadata_meters(gaps: list[dict]) -> str:
    items = []
    for g in gaps:
        pct = round(100 * g["missing"] / g["datasets"]) if g["datasets"] else 0
        items.append(f'<li><div class="meter-label"><span>{E(g["label"])}</span><span class="muted nowrap"><b>{fmt_int(g["missing"])}</b> of {fmt_int(g["datasets"])} missing · {pct}%</span></div>'
                     f'<div class="meter" role="img" aria-label="{pct}% missing"><span class="grow" style="width:{max(pct, 0.6) if g["missing"] else 0}%"></span></div></li>')
    return f'<ul class="meters">{"".join(items)}</ul>'


def all_table(rows: list[dict], counts: dict, active: int, has_usage: bool, metadata_max: int) -> str:
    checks = dict(METADATA_CHECKS)
    body = []
    for r in rows:
        missing = ", ".join(checks[k].split(" (")[0].lower() for k in r["metadata_missing"])
        meta_title = f' data-tip="Missing: {E(missing)}"' if missing else ""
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
    chip_defs = [("active", "All active", active, "on_schedule"), ("problems", "Behind or a year old", counts["behind"] + counts["stale"], "behind"),
                 ("behind", "Behind schedule", counts["behind"], "behind"), ("stale", "No update in a year", counts["stale"], "stale"),
                 ("on_schedule", "On schedule", counts["on_schedule"], "on_schedule"), ("recent", "Updated within a year", counts["recent"], "recent")]
    chips = "".join(f'<button type="button" class="chip" data-status="{s}" aria-pressed="false">'
                    + (f'<span class="sw s-{tone}" aria-hidden="true"></span>' if s != "active" else "")
                    + f'{E(label)} <b>{fmt_int(n)}</b></button>' for s, label, n, tone in chip_defs)
    views_th = th("Views, 12 mo", "views", True) if has_usage else ""
    return (
        f'<div class="chips" role="group" aria-label="Quick filters">{chips}</div>'
        '<div class="filters" role="search">'
        f'<label class="grow-field">Search <span class="field">{icon("search")}<input type="search" id="q" placeholder="Dataset name" autocomplete="off"></span></label>'
        f'<label>Status <select id="fs"><option value="active">All active</option><option value="problems">Behind or a year old</option>{status_opts}<option value="all">Everything, retired too</option></select></label>'
        f'<label>Division <select id="fd"><option value="">All divisions</option>{div_opts}</select></label>'
        '<span id="shown" class="muted" aria-live="polite"></span></div>'
        '<div class="tablewrap tall"><table class="sortable" id="all"><thead><tr>'
        f'{th("Status", "status")}{th("Dataset", "title")}{th("Division", "division")}{th("Stated refresh", "rate")}'
        f'{th("Last refreshed", "last")}{th("Days since", "age", True)}{views_th}{th("Metadata", "meta", True)}'
        f'</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
        '<p id="none" class="empty" hidden>No matches.</p>')


def method(cfg: dict, summary: dict, usage_months: list[str]) -> str:
    windows = "".join(f'<li><b>{E(k)}</b><span>behind after {v} days</span></li>' for k, v in cfg["windows_days"].items())
    usage = ""
    if summary["has_usage"] and usage_months:
        usage = (f'<li>Page views come from the portal\'s own usage dataset ({E(cfg["usage"]["package"])}), '
                 f'adding up every URL variant of each dataset page, {E(usage_months[0][:4])}-{E(usage_months[0][4:])} to {E(usage_months[-1][:4])}-{E(usage_months[-1][4:])}.</li>')
    checks = "".join(f"<li>{E(label)}</li>" for _, label in METADATA_CHECKS)
    return (
        '<div class="card prose"><h3>Freshness rules</h3><p>Each dataset says how often it is refreshed. The check compares that with the portal\'s own '
        '"last refreshed" date. A dataset with a fixed schedule is behind once its last refresh is older than:</p>'
        f'<ul class="windows">{windows}</ul>'
        f'<p>Datasets refreshed "as available" have no schedule to miss, so they are flagged only after {cfg["unscheduled_stale_after_days"]} days without a refresh. '
        f'{E(" and ".join(cfg.get("external_rates", [])))} feeds are served from other systems and are not judged on the catalogue date. '
        f'Datasets marked "{E(" / ".join(cfg.get("frozen_rates", [])))}" are not expected to change.</p></div>'
        f'<div class="card prose"><h3>Metadata checks</h3><p>Each active dataset gets one point for each of these, out of {len(METADATA_CHECKS)}:</p><ul>{checks}</ul></div>'
        '<div class="card prose"><h3>Caveats</h3><ul>'
        '<li>"Last refreshed" is the catalogue\'s timestamp. A dataset can be current at its source while the catalogue date lags, and many datasets carry the date they were moved to the current portal.</li>'
        f'{usage}'
        '<li>The rules are defaults, set in <code>config.json</code>. Change them and the next run uses them.</li></ul></div>')


def downloads(cfg: dict) -> str:
    files = [("data/health.json", "Everything on this page, as JSON"), ("data/datasets.csv", "One row per dataset: status, age, views, metadata"),
             ("data/divisions.csv", "One row per owning division"), ("data/history.csv", "One row per day, to follow the trend"),
             ("feed.xml", "Atom feed: hear when a dataset falls behind or catches up")]
    out = [f'<a class="dl" href="{E(p)}">{icon("rss" if p.endswith(".xml") else "download")}<span><b>{E(p.split("/")[-1])}</b><span>{E(d)}</span></span></a>'
           for p, d in files]
    if cfg.get("repo_url"):
        out.append(f'<a class="dl" href="{E(cfg["repo_url"])}">{icon("code")}<span><b>Source code</b><span>Run it yourself or point it at another CKAN portal</span></span></a>')
    return f'<div class="downloads">{"".join(out)}</div>'


# ---------- the page ----------

CSS = r"""
:root{color-scheme:light dark;
--bg:#f3f5f8;--panel:#fff;--fg:#111827;--muted:#5b6472;--line:#e2e6ec;--accent:#1d5fd6;--on-accent:#fff;--accent-soft:#e8f0fd;--track:#e8ecf2;
--shadow:0 1px 2px rgba(16,24,40,.04),0 4px 14px rgba(16,24,40,.05);--shadow-hi:0 14px 34px rgba(16,24,40,.13);
--behind:#c93a3a;--stale:#f0b429;--on_schedule:#127a4b;--recent:#5a9ae6;--external:#8b95a5;--frozen:#b9c0ca;--unknown:#dcdfe4;--retired:#dcdfe4;
--hero1:#0b1d3a;--hero2:#123b72;--hero3:#0b6273}
@media (prefers-color-scheme:dark){:root{
--bg:#0d1015;--panel:#161a21;--fg:#e7eaf0;--muted:#9aa3b2;--line:#29303a;--accent:#80b1ff;--on-accent:#0b1220;--accent-soft:#1a2843;--track:#262c36;
--shadow:0 1px 2px rgba(0,0,0,.35);--shadow-hi:0 14px 34px rgba(0,0,0,.5);
--behind:#e5534b;--stale:#d4961a;--on_schedule:#2e9e68;--recent:#4f8fd6;--external:#7d8696;--frozen:#5b6270;--unknown:#454a52;--retired:#454a52;
--hero1:#06122a;--hero2:#0c2a57;--hero3:#08475a}}
*{box-sizing:border-box}
html{scroll-padding-top:120px}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-underline-offset:2px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:4px}
.muted{color:var(--muted)}.small{font-size:13px}.nowrap{white-space:nowrap}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.skip{position:absolute;left:-9999px;top:8px;z-index:40;background:var(--panel);padding:8px 12px;border-radius:8px}
.skip:focus{left:12px}

/* top bar and tabs */
.topbar{position:sticky;top:0;z-index:20;background:color-mix(in srgb,var(--bg) 84%,transparent);-webkit-backdrop-filter:saturate(1.6) blur(14px);backdrop-filter:saturate(1.6) blur(14px);border-bottom:1px solid var(--line)}
.topbar .inner{max-width:1200px;margin:0 auto;padding:10px 20px;display:flex;align-items:center;gap:20px}
.brand{display:flex;align-items:center;gap:10px;color:var(--fg);text-decoration:none;white-space:nowrap;line-height:1.15}
.brand .logo{width:32px;height:32px;flex:none}
.brand b{display:block;font-size:15px;letter-spacing:-.01em}
.tabs{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;margin-left:auto;padding:2px}
.tabs::-webkit-scrollbar{display:none}
.tabs a{display:inline-flex;align-items:center;gap:7px;padding:8px 13px;border-radius:999px;color:var(--muted);text-decoration:none;font-weight:600;font-size:14px;white-space:nowrap;transition:background .2s,color .2s}
.tabs a:hover{background:var(--accent-soft);color:var(--fg)}
.tabs a[aria-current=page]{background:var(--accent);color:var(--on-accent)}
.tabs .n{font-size:11px;font-weight:700;background:var(--track);color:var(--muted);border-radius:999px;padding:1px 7px;font-variant-numeric:tabular-nums}
.tabs a[aria-current=page] .n{background:color-mix(in srgb,var(--on-accent) 22%,transparent);color:inherit}
@media (max-width:900px){.topbar .inner{flex-direction:column;align-items:stretch;gap:6px;padding:10px 0 6px}.brand{padding:0 16px}
.tabs{margin:0;padding:2px 16px;-webkit-mask-image:linear-gradient(90deg,transparent,#000 14px,#000 calc(100% - 28px),transparent);mask-image:linear-gradient(90deg,transparent,#000 14px,#000 calc(100% - 28px),transparent)}}

main{max-width:1200px;margin:0 auto;padding:24px 20px 40px}
.js .panel{display:none}
.js .panel.active{display:block;animation:fadeup .45s cubic-bezier(.2,.8,.2,1) both}
.panel+.panel{margin-top:48px}.js .panel+.panel{margin-top:0}
.panel-head{margin:12px 0 22px}
.panel-head h2{font-size:clamp(24px,3vw,30px);line-height:1.15;letter-spacing:-.02em;margin:0 0 6px}
.panel-head h2:focus{outline:none}
.panel-head p{color:var(--muted);max-width:78ch;margin:0;font-size:16px}
.row-title{font-size:19px;letter-spacing:-.01em;margin:30px 0 12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:22px;box-shadow:var(--shadow);min-width:0}
section.card,div.card{margin:0 0 18px}
.card h2{font-size:19px;letter-spacing:-.01em;margin:0 0 4px}
.sub{font-size:13.5px;color:var(--muted);margin:0 0 14px;max-width:85ch}
.sec-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
.more{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:14px;text-decoration:none;white-space:nowrap}
.more svg{width:16px;height:16px;transition:transform .2s}.more:hover svg{transform:translateX(3px)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:18px;align-items:start}
.grid2>.card{margin:0}

/* hero */
.hero{position:relative;overflow:hidden;border-radius:24px;color:#fff;padding:44px 44px 128px;margin:0 0 18px;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:36px;align-items:center;
background:radial-gradient(900px 420px at 88% -12%,rgba(56,189,248,.34),transparent 60%),radial-gradient(760px 400px at -8% 112%,rgba(16,185,129,.26),transparent 60%),linear-gradient(135deg,var(--hero1),var(--hero2) 55%,var(--hero3))}
.hero>*{position:relative;z-index:1}
.live{display:inline-flex;align-items:center;gap:9px;font-size:13px;font-weight:600;color:rgba(255,255,255,.88);background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.18);padding:5px 13px 5px 11px;border-radius:999px;margin:0}
.pulse{width:8px;height:8px;border-radius:50%;background:#4ade80;box-shadow:0 0 0 0 rgba(74,222,128,.7);animation:pulse 2.2s infinite}
.hero h1{font-size:clamp(30px,4.4vw,50px);line-height:1.06;letter-spacing:-.03em;margin:16px 0 14px;max-width:21ch;font-weight:800}
.hero h1 .big{background:linear-gradient(90deg,#ff9b8a,#ffc46b);-webkit-background-clip:text;background-clip:text;color:transparent;font-variant-numeric:tabular-nums}
.hero .lede{font-size:18px;line-height:1.5;color:rgba(255,255,255,.8);max-width:54ch;margin:0}
.hero .lede b{color:#fff}
.hero-search{display:flex;gap:8px;align-items:center;margin-top:24px;max-width:540px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.22);border-radius:14px;padding:6px 6px 6px 14px;transition:background .2s,border-color .2s}
.hero-search:focus-within{background:rgba(255,255,255,.16);border-color:rgba(255,255,255,.55)}
.hero-search svg{width:18px;height:18px;flex:none;color:rgba(255,255,255,.75)}
.hero-search input{flex:1;min-width:0;width:100%;background:transparent;border:0;color:#fff;font:inherit;font-size:16px;padding:8px 4px;outline:none}
.hero-search input::placeholder{color:rgba(255,255,255,.6)}
.hero-search button{font:inherit;font-weight:700;border:0;border-radius:10px;background:#fff;color:#0b1d3a;padding:9px 18px;cursor:pointer;transition:transform .15s}
.hero-search button:hover{transform:translateY(-1px)}
.ring-wrap{position:relative;width:210px;height:210px}
.ring{width:100%;height:100%;display:block}
.ring-track{fill:none;stroke:rgba(255,255,255,.13);stroke-width:11}
.ring-arc{fill:none;stroke-width:11;stroke-linecap:round;animation:ring 1.7s cubic-bezier(.2,.8,.2,1) .25s both}
.ring-label{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.ring-label>span{font-size:50px;font-weight:800;letter-spacing:-.04em;line-height:1;font-variant-numeric:tabular-nums}
.ring-label small{font-size:12.5px;line-height:1.3;color:rgba(255,255,255,.75);max-width:14ch;margin-top:6px}
.skyline{position:absolute;left:0;right:0;bottom:0;width:100%;height:118px;z-index:0}
.skyline .b{fill:rgba(255,255,255,.075);transform-box:fill-box;transform-origin:bottom;animation:rise 1s cubic-bezier(.2,.8,.2,1) both;animation-delay:var(--d)}
.skyline .tw{fill:rgba(255,255,255,.14)}
@media (max-width:760px){.hero{grid-template-columns:minmax(0,1fr);padding:28px 20px 100px;gap:22px;border-radius:20px}.hero .live{font-size:12px}.ring-wrap{width:150px;height:150px}.ring-label>span{font-size:36px}.ring-label small{font-size:11px}.hero .lede{font-size:16px}}

/* KPI tiles */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,172px),1fr));gap:14px;margin:0 0 18px}
@media (max-width:600px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}a.kpi{padding:16px 14px 14px}.kpi-ic{width:32px;height:32px;margin-bottom:8px}.kpi-ic svg{width:18px;height:18px}.kpi .value{font-size:26px}.kpi .label{font-size:12.5px}.kpi .go{display:none}}
a.kpi{position:relative;overflow:hidden;display:flex;flex-direction:column;gap:2px;color:inherit;text-decoration:none;padding:20px 20px 18px;transition:transform .2s,box-shadow .2s,border-color .2s}
a.kpi::before{content:"";position:absolute;inset:0 0 auto;height:4px;background:var(--c,var(--accent))}
a.kpi:hover{transform:translateY(-3px);box-shadow:var(--shadow-hi);border-color:color-mix(in srgb,var(--c,var(--accent)) 45%,var(--line))}
.kpi-ic{width:38px;height:38px;border-radius:11px;display:grid;place-items:center;background:color-mix(in srgb,var(--c,var(--accent)) 15%,transparent);color:var(--c,var(--accent));margin:0 0 12px}
.kpi-ic svg{width:21px;height:21px}
.kpi .label{font-size:13px;color:var(--muted);font-weight:600}
.kpi .value{font-size:34px;font-weight:800;letter-spacing:-.03em;line-height:1.1;font-variant-numeric:tabular-nums}
.kpi .value small{font-size:18px;color:var(--muted);font-weight:700}
.kpi .note{font-size:12.5px;color:var(--muted)}
.kpi .go{position:absolute;right:16px;top:22px;width:18px;height:18px;color:var(--muted);opacity:0;transform:translateX(-6px);transition:opacity .2s,transform .2s}
a.kpi:hover .go{opacity:1;transform:none}

/* status colours */
.s-behind{--c:var(--behind)}.s-stale{--c:var(--stale);--g:#3d2c00}.s-on_schedule{--c:var(--on_schedule)}.s-recent{--c:var(--recent)}
.s-external{--c:var(--external)}.s-frozen{--c:var(--frozen);--g:#374151}.s-unknown{--c:var(--unknown);--g:#374151}.s-retired{--c:var(--retired);--g:#374151}
@media (prefers-color-scheme:dark){.s-frozen,.s-unknown,.s-retired{--g:#fff}}
.seg,.sw,.mix>span,.stack>span{background:var(--c)}
.segbar{display:flex;gap:2px;height:30px;margin:14px 0 12px;border-radius:8px;overflow:hidden;animation:wipe 1.2s cubic-bezier(.2,.8,.2,1) .15s both}
.seg{min-width:3px;transition:filter .2s}.seg:hover{filter:brightness(1.12) saturate(1.1)}
.legend{list-style:none;padding:0;margin:0;display:flex;flex-wrap:wrap;gap:4px 8px;font-size:13.5px}
.legend li{display:flex;align-items:center;gap:7px}
.legend a{display:flex;align-items:center;gap:7px;color:inherit;text-decoration:none;padding:5px 9px;border-radius:9px;transition:background .15s}
.legend a:hover{background:var(--track)}
.legend.small{font-size:12.5px;gap:4px 16px;margin:0 0 12px}
.sw{display:inline-block;width:11px;height:11px;border-radius:3px;flex:none}
.pill{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-weight:600;font-size:12.5px;padding:2px 10px 2px 3px;border-radius:999px;background:color-mix(in srgb,var(--c) 13%,transparent)}
.pill .ic{width:16px;height:16px;color:var(--c);flex:none}

/* stories */
.spots{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:14px;margin:0 0 18px}
a.spot{position:relative;overflow:hidden;display:flex;flex-direction:column;color:inherit;text-decoration:none;transition:transform .2s,box-shadow .2s}
a.spot::after{content:"";position:absolute;right:-50px;top:-50px;width:150px;height:150px;border-radius:50%;background:radial-gradient(closest-side,color-mix(in srgb,var(--c) 22%,transparent),transparent);transition:transform .4s}
a.spot:hover{transform:translateY(-3px);box-shadow:var(--shadow-hi)}
a.spot:hover::after{transform:scale(1.25)}
.spot-ic{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;color:#fff;background:linear-gradient(135deg,var(--c),color-mix(in srgb,var(--c) 62%,#000))}
.spot-ic svg{width:22px;height:22px}
.spot .eyebrow{font-size:11.5px;text-transform:uppercase;letter-spacing:.07em;font-weight:700;color:var(--muted);margin:16px 0 4px}
.spot-title{font-size:17px;font-weight:700;line-height:1.3;margin:0 0 6px;letter-spacing:-.01em}
.spot-text{font-size:14px;color:var(--muted)}

/* ranked list */
ol.rank{list-style:none;margin:6px 0 0;padding:0}
.rank li{display:grid;grid-template-columns:34px minmax(0,1fr) 200px minmax(150px,220px);gap:16px;align-items:center;padding:14px 4px;border-bottom:1px solid var(--line)}
.rank li:last-child{border-bottom:0}
.rk-n{width:32px;height:32px;border-radius:10px;display:grid;place-items:center;font-weight:800;font-size:14px;background:var(--track);color:var(--muted);font-variant-numeric:tabular-nums}
.rank li:nth-child(-n+3) .rk-n{background:linear-gradient(135deg,var(--behind),color-mix(in srgb,var(--behind) 55%,#f0b429));color:#fff}
.rk-main a{font-weight:650;font-size:15px}
.rk-meta{display:block;font-size:13px;color:var(--muted);margin-top:2px}
.rk-status{display:flex;flex-direction:column;align-items:flex-start;gap:3px;font-size:12.5px}
.rk-views{display:flex;flex-direction:column;gap:4px;font-size:12.5px}
.rk-views .bar{display:block;height:8px;background:var(--track);border-radius:0 4px 4px 0;overflow:hidden}
.rk-views .bar span{display:block;height:100%;background:var(--accent);border-radius:0 4px 4px 0}
.rank.compact li{grid-template-columns:30px minmax(0,1fr) minmax(110px,170px);padding:11px 2px}
.rank.compact .rk-status{display:none}
@media (max-width:760px){.rank li,.rank.compact li{grid-template-columns:32px minmax(0,1fr);gap:6px 12px}.rk-status,.rk-views{grid-column:2}}

/* changes and trend */
.changes{list-style:none;padding:0;margin:0;font-size:14px;max-height:430px;overflow:auto}
.changes li{display:flex;gap:10px;align-items:baseline;padding:8px 0;border-bottom:1px solid var(--line)}
.changes .sw{transform:translateY(1px)}
.changes time{color:var(--muted);white-space:nowrap;font-variant-numeric:tabular-nums}
.empty{display:flex;gap:12px;align-items:flex-start;color:var(--muted);font-size:14px;background:var(--track);border-radius:12px;padding:14px 16px;margin:0}
.empty svg{width:22px;height:22px;flex:none;margin-top:1px}
.empty p{margin:0}
.subscribe{display:inline-flex;align-items:center;gap:7px;font-weight:600;font-size:13.5px;text-decoration:none;color:var(--fg);background:var(--track);padding:6px 12px;border-radius:999px;transition:background .2s}
.subscribe:hover{background:var(--accent-soft)}
.subscribe svg{width:16px;height:16px;color:#f97316}
.trend{margin:10px 0 0}
.trend svg{width:100%;height:120px;display:block}
.trend polyline{stroke:var(--behind);stroke-width:2.5;stroke-linejoin:round}
.trend figcaption{display:flex;justify-content:space-between;font-size:13px;color:var(--muted)}
h3.minor{font-size:14px;margin:22px 0 4px}

/* tables */
.tablewrap{overflow:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.tablewrap.tall{max-height:620px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{padding:9px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}
thead th{position:sticky;top:0;background:var(--panel);z-index:1;font-weight:700;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em;white-space:nowrap}
tbody tr{transition:background .12s}
tbody tr:hover{background:color-mix(in srgb,var(--accent) 6%,transparent)}
tbody tr:last-child td{border-bottom:0}
th.num,td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
th button{all:unset;cursor:pointer}
th button:hover{color:var(--fg)}
th[aria-sort=ascending] button::after{content:" ↑"}
th[aria-sort=descending] button::after{content:" ↓"}
td a{font-weight:600}
#all td:nth-child(2){min-width:220px}#all td:nth-child(3){min-width:150px}
.mixcell{min-width:150px}
.mix{display:flex;gap:2px;height:12px;border-radius:4px;overflow:hidden}
.mix>span{min-width:2px}
details.table{margin-top:18px}
details.table summary{cursor:pointer;font-weight:600;font-size:14px;color:var(--accent);margin-bottom:10px}

/* schedules */
.sched{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:14px}
.sched li{display:grid;grid-template-columns:170px minmax(0,1fr) 140px;gap:16px;align-items:center}
.sched .name b{display:block;font-size:15px}
.sched .name span{font-size:12.5px;color:var(--muted)}
.sched .track{height:26px}
.stack{display:flex;gap:2px;height:100%;border-radius:0 6px 6px 0;overflow:hidden}
.stack>span{min-width:3px}
.sched .nums{font-size:13px;color:var(--muted);text-align:right}
.sched .nums b{color:var(--fg)}
@media (max-width:700px){.sched li{grid-template-columns:1fr auto;gap:6px 12px}.sched .track{grid-column:1/-1;grid-row:2;height:20px}}

/* metadata */
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:14px;margin:0 0 18px}
.stat .value{font-size:36px;font-weight:800;letter-spacing:-.03em;line-height:1.1;font-variant-numeric:tabular-nums}
.stat .value small{font-size:18px;color:var(--muted)}
.stat .label{font-size:13px;color:var(--muted);font-weight:600}
.meters{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:16px;font-size:14px}
.meter-label{display:flex;justify-content:space-between;gap:12px;margin:0 0 6px;flex-wrap:wrap}
.meter{height:10px;background:var(--track);border-radius:0 5px 5px 0;overflow:hidden}
.meter span{display:block;height:100%;background:var(--accent);border-radius:0 5px 5px 0}

/* dataset list */
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 16px}
.chip{font:inherit;font-size:13.5px;font-weight:600;display:inline-flex;align-items:center;gap:7px;padding:7px 13px;border-radius:999px;border:1px solid var(--line);background:var(--panel);color:var(--fg);cursor:pointer;transition:background .15s,border-color .15s,transform .15s}
.chip:hover{border-color:var(--accent);transform:translateY(-1px)}
.chip b{font-variant-numeric:tabular-nums;color:var(--muted);font-weight:700}
.chip[aria-pressed=true]{background:var(--fg);border-color:var(--fg);color:var(--bg)}
.chip[aria-pressed=true] b{color:inherit;opacity:.75}
.filters{display:flex;flex-wrap:wrap;gap:12px 16px;align-items:end;margin:0 0 14px;font-size:13px}
.filters label{display:flex;flex-direction:column;gap:5px;color:var(--muted);font-weight:600}
.filters .grow-field{flex:1 1 260px}
.field{display:flex;align-items:center;gap:8px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:0 10px;transition:border-color .15s,box-shadow .15s}
.field:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 20%,transparent)}
.field svg{width:16px;height:16px;color:var(--muted);flex:none}
.field input{flex:1;min-width:0;border:0;background:transparent;font:inherit;font-size:14px;color:var(--fg);padding:9px 0;outline:none}
.filters select{font:inherit;font-size:14px;color:var(--fg);background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:9px 10px;min-width:190px}
#shown{margin-left:auto;padding-bottom:9px;font-weight:600}
#none{margin-top:12px}

/* about */
.prose p,.prose li{max-width:80ch}
.prose h3{font-size:16px;margin:0 0 6px}
.windows{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.windows li{background:var(--track);border-radius:10px;padding:8px 12px;font-size:13.5px}
.windows b{display:block}
.windows span{color:var(--muted)}
.downloads{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:12px;margin:0 0 18px}
a.dl{display:flex;gap:12px;align-items:flex-start;padding:16px;border:1px solid var(--line);border-radius:14px;text-decoration:none;color:inherit;background:var(--panel);box-shadow:var(--shadow);transition:border-color .2s,transform .2s}
a.dl:hover{border-color:var(--accent);transform:translateY(-2px)}
a.dl>svg{width:22px;height:22px;color:var(--accent);flex:none;margin-top:1px}
a.dl b{display:block;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13.5px}
a.dl span span{display:block;font-size:13px;color:var(--muted);margin-top:2px}

footer{max-width:1200px;margin:0 auto;padding:22px 20px 40px;font-size:13px;color:var(--muted);border-top:1px solid var(--line)}
footer p{margin:0 0 6px}

/* raccoon */
.raccoon{position:fixed;right:22px;bottom:12px;width:84px;z-index:15;padding:0;border:0;background:none;cursor:pointer;-webkit-tap-highlight-color:transparent;animation:peek .9s cubic-bezier(.2,.9,.3,1.25) .9s both}
.raccoon:focus-visible{outline:2px solid var(--accent);outline-offset:4px;border-radius:14px}
.raccoon svg{display:block;width:100%;height:auto;overflow:visible;filter:drop-shadow(0 6px 10px rgba(16,24,40,.12));transition:transform .25s cubic-bezier(.2,.8,.2,1.3)}
.raccoon:hover svg{transform:rotate(-6deg) scale(1.06)}
.raccoon svg.rc-hop{animation:hop .55s cubic-bezier(.2,.8,.2,1)}
.rc-bubble{position:fixed;right:22px;bottom:124px;z-index:16;max-width:260px;background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:14px;padding:11px 15px;font-size:14px;line-height:1.45;box-shadow:var(--shadow-hi);animation:pop .28s cubic-bezier(.2,.8,.2,1.3) both}
.rc-bubble::after{content:"";position:absolute;right:36px;bottom:-7px;width:12px;height:12px;background:var(--panel);border-right:1px solid var(--line);border-bottom:1px solid var(--line);transform:rotate(45deg)}
.rc-bubble a{font-weight:600}
.rc-n{display:block;margin-top:5px;font-size:11.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.rc-float{animation:hover 3.2s ease-in-out infinite}
.rc-shadow{fill:rgba(16,24,40,.16);transform-box:fill-box;transform-origin:center;animation:shadow 3.2s ease-in-out infinite}
.rc-tail{transform-box:view-box;transform-origin:64px 92px;animation:wag 2.6s ease-in-out infinite}
.rc-eye{transform-box:fill-box;transform-origin:center;animation:blink 5.5s infinite}
@media (prefers-color-scheme:dark){.rc-shadow{fill:rgba(0,0,0,.45)}.raccoon svg{filter:none}}
@media (max-width:600px){.raccoon{width:58px;right:10px;bottom:8px}.rc-bubble{right:10px;bottom:86px;max-width:calc(100vw - 20px)}.rc-bubble::after{right:22px}}
@keyframes peek{from{transform:translateY(130%)}}
@keyframes hover{0%,100%{transform:translateY(0)}50%{transform:translateY(-9px)}}
@keyframes shadow{0%,100%{transform:scaleX(1);opacity:1}50%{transform:scaleX(.72);opacity:.55}}
@keyframes wag{0%,100%{transform:rotate(0)}50%{transform:rotate(-14deg)}}
@keyframes hop{30%{transform:translateY(-16px) rotate(-5deg)}60%{transform:translateY(0)}80%{transform:translateY(-4px)}}
@keyframes pop{from{opacity:0;transform:translateY(8px) scale(.96)}}
@keyframes blink{0%,93%,100%{transform:scaleY(1)}95%{transform:scaleY(.1)}}

/* tooltip */
.tip{position:fixed;left:0;top:0;z-index:50;pointer-events:none;background:var(--fg);color:var(--bg);font-size:12.5px;font-weight:600;padding:6px 10px;border-radius:8px;opacity:0;transition:opacity .12s;max-width:320px;box-shadow:0 8px 24px rgba(0,0,0,.22)}
.tip.on{opacity:1}

/* motion */
.grow{transform-origin:left;animation:growx 1.1s cubic-bezier(.2,.8,.2,1) .12s both}
@keyframes growx{from{transform:scaleX(0)}}
@keyframes wipe{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes rise{from{transform:scaleY(0)}}
@keyframes ring{from{stroke-dashoffset:var(--c0)}}
@keyframes fadeup{from{opacity:0;transform:translateY(10px)}}
@keyframes pulse{70%{box-shadow:0 0 0 10px rgba(74,222,128,0)}100%{box-shadow:0 0 0 0 rgba(74,222,128,0)}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
@media print{.topbar,.chips,.filters,.hero-search,.skip,.raccoon,.rc-bubble{display:none}.js .panel{display:block!important}.tablewrap.tall{max-height:none;overflow:visible}
.hero{color:#000;background:none;border:1px solid #ccc}.hero .lede,.ring-label small{color:#333}.skyline{display:none}}
"""

JS = r"""
(function(){
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var panels = {}, order = [];
  document.querySelectorAll('.panel').forEach(function(p){ panels[p.id] = p; order.push(p.id); });
  var nav = document.querySelector('.tabs'), links = nav.querySelectorAll('a');
  var baseTitle = document.title, current = null;

  function parse(){
    var raw = location.hash.slice(1), i = raw.indexOf('?');
    var id = i < 0 ? raw : raw.slice(0, i), params = {};
    if (i >= 0) raw.slice(i + 1).split('&').forEach(function(kv){
      if (!kv) return;
      var j = kv.indexOf('='), k = j < 0 ? kv : kv.slice(0, j), v = j < 0 ? '' : kv.slice(j + 1);
      try { params[decodeURIComponent(k)] = decodeURIComponent(v.replace(/\+/g, ' ')); } catch (e) {}
    });
    if (!panels[id]) id = order[0];
    return {id: id, params: params};
  }

  function countUp(root){
    root.querySelectorAll('[data-count]:not([data-done])').forEach(function(el){
      el.setAttribute('data-done', '');
      if (reduce) return;
      var to = parseFloat(el.getAttribute('data-count')), dec = +(el.getAttribute('data-dec') || 0);
      var suffix = el.getAttribute('data-suffix') || '', final = el.textContent, t0 = null, dur = 1200;
      function fmt(v){ return v.toLocaleString('en-CA', {minimumFractionDigits: dec, maximumFractionDigits: dec}) + suffix; }
      function step(ts){
        if (t0 === null) t0 = ts;
        var p = Math.min(1, (ts - t0) / dur), e = 1 - Math.pow(1 - p, 3);
        el.textContent = p < 1 ? fmt(to * e) : final;
        if (p < 1) requestAnimationFrame(step);
      }
      el.textContent = fmt(0);
      requestAnimationFrame(step);
    });
  }

  function show(fromNav){
    var r = parse();
    if (r.id !== current){
      order.forEach(function(k){ panels[k].classList.toggle('active', k === r.id); });
      links.forEach(function(a){
        var on = a.getAttribute('href') === '#' + r.id;
        if (on){
          a.setAttribute('aria-current', 'page');
          nav.scrollLeft = a.offsetLeft - nav.clientWidth / 2 + a.offsetWidth / 2;
        } else a.removeAttribute('aria-current');
      });
      document.title = (r.id === order[0] ? '' : panels[r.id].getAttribute('data-title') + ' · ') + baseTitle;
      current = r.id;
      countUp(panels[r.id]);
    }
    if (r.id === 'datasets') setFilters(r.params);
    if (fromNav){
      window.scrollTo(0, 0);
      var h = panels[r.id].querySelector('h1, h2');
      if (h){ h.setAttribute('tabindex', '-1'); h.focus({preventScroll: true}); }
    }
  }

  /* dataset list: search, filters, quick-filter chips */
  var q = document.getElementById('q'), fs = document.getElementById('fs'), fd = document.getElementById('fd');
  var shown = document.getElementById('shown'), none = document.getElementById('none'), all = document.getElementById('all');
  var chips = document.querySelectorAll('.chip');
  function has(sel, v){ return Array.prototype.some.call(sel.options, function(o){ return o.value === v; }); }
  function apply(updateUrl){
    if (!all) return;
    var text = q.value.trim().toLowerCase(), s = fs.value, d = fd.value, n = 0;
    Array.prototype.forEach.call(all.tBodies[0].rows, function(r){
      var st = r.getAttribute('data-status');
      var okS = s === 'all' || (s === 'active' && st !== 'retired') || (s === 'problems' && (st === 'behind' || st === 'stale')) || s === st;
      var okD = !d || r.getAttribute('data-division') === d;
      var okQ = !text || r.cells[1].textContent.toLowerCase().indexOf(text) >= 0;
      var ok = okS && okD && okQ; r.hidden = !ok; if (ok) n++;
    });
    shown.textContent = n.toLocaleString('en-CA') + (n === 1 ? ' dataset' : ' datasets');
    none.hidden = n > 0;
    chips.forEach(function(c){ c.setAttribute('aria-pressed', String(c.getAttribute('data-status') === s)); });
    if (updateUrl && history.replaceState){
      var p = [];
      if (q.value.trim()) p.push('q=' + encodeURIComponent(q.value.trim()));
      if (s !== 'active') p.push('status=' + encodeURIComponent(s));
      if (d) p.push('division=' + encodeURIComponent(d));
      history.replaceState(null, '', '#datasets' + (p.length ? '?' + p.join('&') : ''));
    }
  }
  function setFilters(p){
    if (!all) return;
    q.value = p.q || '';
    fs.value = p.status && has(fs, p.status) ? p.status : 'active';
    fd.value = p.division && has(fd, p.division) ? p.division : '';
    apply(false);
  }
  if (all){
    [q, fs, fd].forEach(function(el){ el.addEventListener('input', function(){ apply(true); }); });
    chips.forEach(function(c){ c.addEventListener('click', function(){ fs.value = c.getAttribute('data-status'); apply(true); }); });
  }

  /* hero search jumps to the dataset list */
  var hf = document.getElementById('hero-search');
  if (hf) hf.addEventListener('submit', function(e){
    e.preventDefault();
    var v = document.getElementById('hq').value.trim();
    location.hash = '#datasets' + (v ? '?q=' + encodeURIComponent(v) : '');
  });

  /* sortable tables */
  function val(td){ var v = td.getAttribute('data-v'); return v === null ? td.textContent.trim().toLowerCase() : v; }
  document.querySelectorAll('table.sortable').forEach(function(table){
    var heads = table.querySelectorAll('thead th');
    heads.forEach(function(th, i){
      var b = th.querySelector('button'); if (!b) return;
      b.addEventListener('click', function(){
        var asc = th.getAttribute('aria-sort') !== 'ascending';
        heads.forEach(function(h){ h.removeAttribute('aria-sort'); });
        th.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
        var num = th.classList.contains('num'), body = table.tBodies[0];
        var rows = Array.prototype.slice.call(body.rows);
        rows.sort(function(a, b){
          var x = val(a.cells[i]), y = val(b.cells[i]);
          if (num){ x = parseFloat(x) || 0; y = parseFloat(y) || 0; return asc ? x - y : y - x; }
          return asc ? x.localeCompare(y) : y.localeCompare(x);
        });
        rows.forEach(function(r){ body.appendChild(r); });
      });
    });
  });

  /* hover tooltips for bars and scores */
  var tip = document.createElement('div'); tip.className = 'tip'; tip.setAttribute('aria-hidden', 'true'); document.body.appendChild(tip);
  document.addEventListener('pointerover', function(e){
    var t = e.target.closest ? e.target.closest('[data-tip]') : null;
    if (!t){ tip.classList.remove('on'); return; }
    tip.textContent = t.getAttribute('data-tip'); tip.classList.add('on');
  });
  document.addEventListener('pointermove', function(e){
    if (!tip.classList.contains('on')) return;
    var x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8), y = e.clientY + 18;
    if (y + tip.offsetHeight > window.innerHeight - 8) y = e.clientY - tip.offsetHeight - 12;
    tip.style.transform = 'translate(' + x + 'px,' + y + 'px)';
  });
  window.addEventListener('scroll', function(){ tip.classList.remove('on'); }, {passive: true});

  /* the raccoon: each click shows the next fact */
  var rc = document.getElementById('raccoon'), bub = document.getElementById('rc-bubble');
  var live = document.getElementById('rc-live'), factsEl = document.getElementById('rc-facts');
  if (rc && bub && factsEl){
    var facts = JSON.parse(factsEl.textContent), k = 0, art = rc.querySelector('svg');
    var say = function(){
      var f = facts[k % facts.length], n = k % facts.length + 1; k++;
      bub.textContent = '';
      bub.appendChild(document.createTextNode(f.text));
      if (f.href){ var a = document.createElement('a'); a.href = f.href; a.textContent = f.link; bub.appendChild(a); }
      if (f.post) bub.appendChild(document.createTextNode(f.post));
      var c = document.createElement('span'); c.className = 'rc-n'; c.textContent = n + ' / ' + facts.length; bub.appendChild(c);
      bub.hidden = false; rc.setAttribute('aria-expanded', 'true');
      live.textContent = f.text + (f.link || '') + (f.post || '');
      bub.style.animation = 'none'; void bub.offsetWidth; bub.style.animation = '';
      art.classList.remove('rc-hop'); void art.getBoundingClientRect(); art.classList.add('rc-hop');
    };
    var hush = function(){ bub.hidden = true; rc.setAttribute('aria-expanded', 'false'); };
    rc.addEventListener('click', function(e){ e.stopPropagation(); say(); });
    bub.addEventListener('click', function(e){ e.stopPropagation(); });
    document.addEventListener('click', function(){ if (!bub.hidden) hush(); });
    document.addEventListener('keydown', function(e){ if (e.key === 'Escape' && !bub.hidden){ hush(); rc.focus(); } });
    window.addEventListener('hashchange', hush);
  }

  window.addEventListener('hashchange', function(){ show(true); });
  show(false);
  if (location.hash) window.scrollTo(0, 0);
})();
"""


def render_html(cfg, summary, rows, divisions, rates, gaps, first, history, changes, usage_months) -> str:
    c = summary["counts"]
    has_usage = summary["has_usage"]
    title = cfg["report_title"]
    place = cfg.get("place", "")
    active = [r for r in rows if r["status"] != "retired"]
    n_active = len(active)
    n_behind, n_stale = c["behind"], c["stale"]
    pct = summary["pct_on_schedule"]
    meta_max = summary["metadata_max"]

    # hero
    noun = (f"{place} " if place else "") + plural(n_behind, "dataset", "datasets")
    h1 = (f'<span class="big">{count(n_behind)}</span> {E(noun)} {plural(n_behind, "is", "are")} behind '
          f'{plural(n_behind, "its", "their")} stated refresh schedule')
    verb = plural(n_stale, "hasn’t", "haven’t")
    lede = f'Another <b>{fmt_int(n_stale)}</b> {verb} been refreshed in over a year.'
    plain = (f'{n_behind:,} of {n_active:,} active datasets on {cfg["portal_name"]} are behind their stated refresh schedule, '
             f'and {n_stale:,} more {verb} been refreshed in over a year.')

    # KPI tiles
    kpis = [
        kpi(tab_href("datasets"), "db", "", "Active datasets", count(n_active), f'{fmt_int(c["retired"])} retired'),
        kpi(tab_href("schedules"), "check", "on_schedule", "On schedule", count(pct, suffix="%") if pct is not None else "—",
            f'{fmt_int(c["on_schedule"])} of {fmt_int(summary["scheduled"])}'),
        kpi(tab_href("datasets", status="behind"), "alert", "behind", "Behind schedule", count(n_behind), ""),
        kpi(tab_href("datasets", status="stale"), "cal", "stale", "No update in over a year", count(n_stale), ""),
    ]
    kpis.append(kpi(tab_href("metadata"), "tag", "", "Average metadata score",
                    f'{count(summary["metadata_avg"], dec=1)}<small>/{meta_max}</small>', ""))

    top = first[:5]
    preview = (rank_list(top, has_usage, compact=True) if top else
               '<p class="muted">Nothing to fix first: no dataset that people use is behind schedule or a year old.</p>')
    overview = f"""
<div class="hero">
<div class="hero-text">
<p class="live"><span class="pulse" aria-hidden="true"></span>Checked {E(fmt_date(summary["date"]))}</p>
<h1 id="h-overview">{h1}</h1>
<p class="lede">{lede}</p>
<form class="hero-search" id="hero-search" role="search" action="#datasets"><label class="sr" for="hq">Find a dataset</label>{icon("search")}
<input id="hq" type="search" placeholder="Find a dataset" autocomplete="off"><button type="submit">Search</button></form>
</div>
{ring(pct)}
{skyline()}
</div>
<div class="kpis">{"".join(kpis)}</div>
<section class="card"><div class="sec-head"><h2>Status of active datasets</h2><a class="more" href="{tab_href("datasets")}">Browse all {icon("arrow")}</a></div>
{status_bar(summary)}</section>
{spotlights(rows, divisions, first, has_usage)}
<div class="grid2">
<section class="card"><div class="sec-head"><h2>Fix first</h2>{f'<a class="more" href="{tab_href("fix-first")}">See all {len(first)} {icon("arrow")}</a>' if first else ""}</div>
<p class="sub">Most viewed first.</p>{preview}</section>
<section class="card"><div class="sec-head"><h2>What changed</h2><a class="subscribe" href="feed.xml">{icon("rss")}Subscribe</a></div>
{changes_list(changes)}
<h3 class="minor">Behind or a year old, over time</h3>{trend(history)}</section>
</div>"""

    fix_note = (f"Behind schedule or no update in a year, with at least {cfg['fix_first_min_views']:,} page views in the last 12 months. Most viewed first."
                if has_usage else "Behind schedule or no update in a year. Oldest first.")
    fix_body = (f'<div class="card">{rank_list(first, has_usage)}</div>' if first else
                '<div class="empty">Nothing to fix first: no dataset that people use is behind schedule or a year old.</div>')

    perfect = sum(1 for r in active if r["metadata_score"] == meta_max)
    facts = raccoon_facts(summary, rows, divisions, rates, first, changes, meta_max, has_usage)
    tabs = [
        ("overview", "Overview", None, overview),
        ("fix-first", "Fix first", len(first),
         f'<div class="panel-head"><h2 id="h-fix-first">Fix first</h2><p>{E(fix_note)}</p></div>{fix_body}'),
        ("divisions", "Divisions", None,
         '<div class="panel-head"><h2 id="h-divisions">By division</h2></div>'
         f'<div class="card">{division_table(divisions, rows, has_usage, meta_max)}</div>'),
        ("schedules", "Schedules", None,
         '<div class="panel-head"><h2 id="h-schedules">By stated schedule</h2></div>'
         f'<div class="card">{schedule_bars(rates)}<details class="table"><summary>Show as a table</summary>{rate_table(rates)}</details></div>'),
        ("metadata", "Metadata", None,
         '<div class="panel-head"><h2 id="h-metadata">Metadata gaps</h2></div>'
         f'<div class="stats"><div class="card stat"><span class="label">Average score</span><div class="value">{count(summary["metadata_avg"], dec=1)}<small>/{meta_max}</small></div></div>'
         f'<div class="card stat"><span class="label">Perfect {meta_max}/{meta_max}</span><div class="value">{count(perfect)}</div><span class="muted small">of {fmt_int(n_active)} active datasets</span></div></div>'
         f'<div class="card"><h2>Missing, by check</h2>{metadata_meters(gaps)}</div>'),
        ("datasets", "All datasets", n_active,
         '<div class="panel-head"><h2 id="h-datasets">Every dataset</h2></div>'
         f'<div class="card">{all_table(rows, c, n_active, has_usage, meta_max)}</div>'),
        ("about", "About", None,
         '<div class="panel-head"><h2 id="h-about">How it works</h2><p>An independent check of the refresh dates and metadata '
         f'published on <a href="{E(cfg["portal_url"])}">{E(cfg["portal_name"])}</a>.</p></div>'
         f'{method(cfg, summary, usage_months)}<h2 class="row-title">Download the data</h2>{downloads(cfg)}'),
    ]
    nav = "".join(f'<a href="#{tid}">{E(label)}' + (f' <span class="n">{n:,}</span>' if n else "") + "</a>" for tid, label, n, _ in tabs)
    panels = "\n".join(f'<section class="panel" id="{tid}" data-title="{E(label)}" aria-labelledby="h-{tid}">{body}</section>'
                       for tid, label, _, body in tabs)
    og_url = f'<meta property="og:url" content="{E(cfg["site_url"])}">' if cfg.get("site_url") else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(plain)}">
<meta property="og:type" content="website"><meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(plain)}">{og_url}
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#0b1d3a">
<link rel="icon" href="{FAVICON}">
<link rel="alternate" type="application/atom+xml" title="{E(title)}: changes" href="feed.xml">
<script>document.documentElement.className += ' js';</script>
<style>{CSS}</style>
</head>
<body>
{symbols()}
<a class="skip" href="#main">Skip to content</a>
<header class="topbar"><div class="inner">
<a class="brand" href="#overview">{LOGO}<span><b>{E(title)}</b></span></a>
<nav class="tabs" aria-label="Sections">{nav}</nav>
</div></header>
<main id="main">
{panels}
</main>
<footer>
<p>{E(cfg["licence_note"])} This is an independent project and is not produced, endorsed or maintained by the City of Toronto.</p>
<p>Checked {E(fmt_date(summary["date"]))}{f' · <a href="{E(cfg["repo_url"])}">source code</a>' if cfg.get("repo_url") else ""}</p>
</footer>
{raccoon(facts)}
<script>{JS}</script>
</body>
</html>
"""
