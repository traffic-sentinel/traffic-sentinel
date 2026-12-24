"""A printable council report (open it, then print to PDF)."""

from __future__ import annotations

from html import escape
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from .. import audit
from ..database import utcnow
from ..models import Authority
from . import insight

STYLE = """body{font:15px/1.5 system-ui,sans-serif;color:#15211c;max-width:52rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.7rem;margin-bottom:0}h2{font-size:1.15rem;margin-top:2rem}table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:.4rem .5rem;border-bottom:1px solid #cfd8d3}td.n,th.n{text-align:right;
  font-variant-numeric:tabular-nums}
.muted{color:#56655e}@media print{body{margin:0}h2{break-after:avoid}tr{break-inside:avoid}}"""
WORDS = {"PRIORITY": "Priority", "WATCH": "Watch", "TYPICAL": "Typical", "NOT_ENOUGH_DATA": "Not enough data"}


def _table(heads: list[str], rows: list[list], numeric: set[int]) -> str:
    def cells(tag: str, values: list) -> str:
        return "".join(f'<{tag}{" class=n" if i in numeric else ""}>{escape(str(v))}</{tag}>'
                       for i, v in enumerate(values))
    return (f"<table><thead><tr>{cells('th', heads)}</tr></thead><tbody>"
            + "".join(f"<tr>{cells('td', r)}</tr>" for r in rows) + "</tbody></table>")


def render_report(db: Session, authority: Authority, years: int) -> str:
    ranking = insight.screening(db, authority, years, insight.INJURY)
    pattern = insight.patterns(db, authority, years)
    groups = insight.clusters(db, authority, years, 75, 3)
    now = utcnow().astimezone(ZoneInfo(authority.timezone))
    parts = [f"<h1>Road safety report: {escape(authority.name)}</h1>",
             f'<p class="muted">Prepared {now:%d %B %Y, %H:%M} local time, from the crash records '
             f"{escape(authority.name)} entered in Traffic Sentinel.</p>",
             "<h2>Crashes on record</h2>",
             f"<p>{pattern['crashes']} crashes and {pattern['deaths']} deaths in the last {years} years.</p>"]
    if pattern["crashes"]:
        parts.append(_table(["Severity", "Crashes"],
                            [[k.replace("_", " ").capitalize(), v] for k, v in pattern["by_severity"].items()], {1}))
        peak = max(range(24), key=lambda h: pattern["by_hour"][h])
        parts.append(f"<p>The busiest hour is {peak:02}:00 to {(peak + 1) % 24:02}:00 "
                     f"({pattern['by_hour'][peak]} crashes).</p>")
    parts.append("<h2>Sites to look at first</h2>")
    if ranking["status"] != "OK":
        parts.append(f"<p>{escape(ranking['reason'])}</p>")
    else:
        parts.append(f"<p>Injury crashes from {ranking['from']:%d %b %Y} to {ranking['to']:%d %b %Y}. "
                     "“Expected” corrects each site for chance, using similar sites.</p>")
        measured = [s for s in ranking["sites"] if s["crashes_per_million_vehicles"] is not None]
        parts.append(_table(
            ["Site", "Group", "Crashes", "Expected a year", "Similar sites a year", "Result"],
            [[s["name"], s["reference_group"].replace("_", " "), f"{s['crashes']:g}",
              "–" if s["expected_per_year"] is None else f"{s['expected_per_year']:.1f}",
              "–" if s["group_mean_per_year"] is None else f"{s['group_mean_per_year']:.1f}",
              WORDS[s["status"]]] for s in ranking["sites"][:20]], {2, 3, 4}))
        if measured:
            parts.append("<h2>Crashes compared with traffic</h2><p>Only sites counted through all 24 hours "
                         "of the day are listed. This does not change the ranking.</p>")
            parts.append(_table(["Site", "Vehicles a day", "Crashes per million vehicles"],
                                [[s["name"], f"{s['vehicles_per_day']:,.0f}",
                                  f"{s['crashes_per_million_vehicles']:.2f}"] for s in measured[:20]], {1, 2}))
    if groups:
        parts.append("<h2>Clusters away from known sites</h2>")
        parts.append(_table(["Location", "Crashes", "Fatal"],
                            [[f"{g['lat']}, {g['lon']}", g["crashes"], g["fatal_crashes"]]
                             for g in groups[:15]], {1, 2}))
    parts.append("<h2>How to read this</h2><p>A priority site has more crashes than similar sites, by more "
                 "than chance is likely to explain. It is a reason to inspect the site, not proof of a cause. "
                 "The ranking does not account for traffic volume. Crashes nobody reported are not here.</p>")
    mark = audit.newest(db, authority.id)
    if mark:
        code = " ".join(mark[1][i:i + 4] for i in range(0, len(mark[1]), 4))
        parts.append(f"<h2>Check this report later</h2><p>Audit record {mark[0]}, fingerprint "
                     f"<strong>{code}</strong>. Enter both in the console to see whether the audit trail "
                     "up to this point has been altered since. Keep this page outside the system.</p>")
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width"><title>Road safety report: {escape(authority.name)}</title>'
            f"<style>{STYLE}</style><body>{''.join(parts)}</body></html>")
