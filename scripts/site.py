#!/usr/bin/env python3
"""Build the shared guide page and the personal schedule page as static HTML."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from html import escape
import json
import math
import re
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any
from urllib.parse import quote, quote_plus, urlparse

if __package__:
    from .reinvent import (
        EVENT_CATEGORIES, EVENT_INTENT, EVENT_REGISTRATION, ROOT, ValidationError, check_schedule,
        event_relation, is_text, parse_time, read_json, require_valid_catalog, require_valid_events,
        timezone, valid_date, validate_url,
    )
else:
    from reinvent import (
        EVENT_CATEGORIES, EVENT_INTENT, EVENT_REGISTRATION, ROOT, ValidationError, check_schedule,
        event_relation, is_text, parse_time, read_json, require_valid_catalog, require_valid_events,
        timezone, valid_date, validate_url,
    )

OUT_DIR = ROOT / "local-data" / "site"
CONFIG = ROOT / "local-data" / "site.json"
MANIFEST_HOOK = Path.home() / ".claude" / "hooks" / "html-artifact-manifest.sh"
WEEKDAYS = "月火水木金土日"
TIP_CATEGORIES = ("準備・荷造り", "出入国・乗り継ぎ", "ホテル", "移動", "セッション・予約", "日本語サポート", "持ち物・服装", "食事", "体調", "通信・お金", "夜・イベント", "英語・現地", "天気", "緊急時", "空き時間", "ショー", "カジノ", "観光・買い物")
PRIVATE_GUIDE = ROOT / "private" / "guide-private.json"
REFRESH_STATUS = ROOT / "local-data" / "refresh" / "latest.json"
# AWS What's New items with each project main's adoption verdict (private/whats-new-tools/digest.py).
WHATS_NEW = ROOT / "local-data" / "whats-new" / "digest.json"
WHATS_NEW_ITEMS = ROOT / "local-data" / "whats-new" / "items.jsonl"
# AWS Architecture Icons package, unzipped (https://aws.amazon.com/architecture/icons/). AWS assets: never committed.
AWS_ICONS = ROOT / "local-data" / "aws-icons" / "src"
# Daily refresh outcome -> label on the personal page; "error"/"skipped" get the review badge.
REFRESH_OUTCOMES = {"unchanged": "変化なし", "changed": "更新あり", "skipped": "スキップ", "error": "失敗"}
# Private plan kind -> (badge class, badge label, status column).
PLAN_KINDS = {None: ("b-ev", "非公開", "行く"), "meal": ("b-meal", "食事", "目安"), "travel": ("b-trip", "移動", "確定"),
              "prep": ("b-prep", "予習", "目安"), "show": ("b-ev", "ショー", "確定"), "sight": ("b-ev", "観光", "確定")}

# Venue colors: (bg, text). Venues pick one by name in guide.json.
VENUE_COLORS = {
    "violet": ("#ece3fb", "#5b2a9e"),
    "rose": ("#fbe0e6", "#9b1c3c"),
    "amber": ("#fbe9c7", "#7a4d00"),
    "olive": ("#e6efcf", "#4b5e12"),
    "indigo": ("#e0e5fb", "#2e3f9e"),
    "green": ("#d9f0e1", "#146b3a"),
}
VENUE_CSS = "\n".join(f".c-{name}{{--pbg:{bg};--pfg:{fg}}}" for name, (bg, fg) in VENUE_COLORS.items())


CSS = """
:root{color-scheme:light;--venuebg:#fbe3cf;--venuefg:#8a3d06;--stnbg:#dcedf4;--bg:#f7f6f3;--card:#fff;--fg:#1f2328;--mut:#5f6670;--line:#e3e1dc;--acc:#b4530f;--acc2:#0f6b8f;--warn:#9a3b00;--warnbg:#fff1e5;--chip:#efece6;--ok:#1b6e3a}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%;scroll-padding-top:56px}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.75 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif}
a{color:var(--acc2)}
.wrap{max-width:980px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:1.6rem;margin:0 0 4px}
.lead{color:var(--mut);margin:0 0 16px}
nav{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:.9rem;margin:0 0 8px}
.note{background:var(--warnbg);border-left:4px solid var(--warn);padding:10px 14px;border-radius:6px;margin:12px 0 20px}
h2{font-size:1.25rem;border-bottom:2px solid var(--acc);padding-bottom:4px;margin:36px 0 12px}
h3{font-size:1.05rem;margin:22px 0 8px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.9rem;background:var(--card)}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:var(--chip)}
td.tm{white-space:nowrap;font-variant-numeric:tabular-nums}
.en{color:var(--mut);font-size:.8rem}
.mut{color:var(--mut)}
.id{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--acc)}
.badge{display:inline-block;font-size:.74rem;border-radius:4px;padding:0 6px;border:1px solid currentColor;white-space:nowrap}
.b-ok{color:var(--ok)}.b-rev{color:var(--warn);background:var(--warnbg)}.b-ev{color:var(--acc2)}.b-meal{color:var(--venuefg);background:var(--venuebg)}.b-trip{color:var(--fg);background:var(--chip)}.b-prep{color:var(--acc2);text-decoration:none}a.b-prep.ok{color:var(--ok)}
.prep-lead{margin:0 0 10px}.prep-lead b{font-size:1.35rem;font-variant-numeric:tabular-nums;color:var(--acc2)}
ol.prep{list-style:none;margin:0;padding:0;border-left:2px solid var(--line)}
ol.prep>li{position:relative;padding:4px 0 14px 18px;scroll-margin-top:12px}
ol.prep>li::before{content:"";position:absolute;left:-7px;top:10px;width:12px;height:12px;border-radius:50%;background:var(--bg);border:2px solid var(--acc2)}
ol.prep>li.all::before{background:var(--ok);border-color:var(--ok)}
ol.prep>li:target{background:var(--card);border-radius:0 8px 8px 0}
.prep-when{font-size:.82rem;color:var(--mut);font-variant-numeric:tabular-nums}
.prep-count{float:right;font-size:.82rem;color:var(--mut);font-variant-numeric:tabular-nums}
ul.wn{margin:4px 0 12px;padding:0;list-style:none}li{overflow-wrap:anywhere}
ul.wn>li{display:flex;gap:10px;align-items:flex-start;padding:7px 0;border-bottom:1px solid var(--line);line-height:1.5}
ul.wn>li>div{min-width:0;flex:1}
.ic{flex:0 0 32px;width:32px;height:32px;border-radius:6px;background-color:var(--chip);background-size:contain;background-repeat:no-repeat;margin-top:2px}
.wm{font-size:.8rem;color:var(--mut)}
.room{font-size:.85rem;font-weight:600}
ul.todo{list-style:none;margin:4px 0 0;padding:0;font-size:.92rem}
ul.todo li{padding-left:1.5em;text-indent:-1.5em}
ul.todo li::before{content:"\\2610";display:inline-block;width:1.5em;text-indent:0;color:var(--acc2)}
ul.todo li.done{color:var(--mut);text-decoration:line-through}
ul.todo li.done::before{content:"\\2611";color:var(--ok)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px}
.c{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px}
.c h4{font-size:.98rem;margin:0 0 4px;line-height:1.45}
.c p{margin:0;font-size:.9rem}
.src{font-size:.76rem;color:var(--mut);margin-top:6px}
.mapwrap{overflow-x:auto;max-width:640px;margin:0 0 12px}
svg.map{display:block;width:100%;min-width:540px;height:auto;background:#c9e3ec;border:1px solid var(--line);border-radius:10px;margin:0}
svg.map text{fill:var(--fg);font-size:13px}
svg.map .land{fill:#c9e3ec}
svg.map polyline{fill:none;stroke-linecap:round;stroke-linejoin:round}
svg.map .st{stroke:#fff;stroke-width:5}
svg.map .fwy-edge{stroke:#9dbfcc;stroke-width:10}
svg.map .fwy{stroke:#fdfcf3;stroke-width:7}
svg.map .strip-edge{stroke:#fff;stroke-width:10}
svg.map .strip{stroke:#2f9e44;stroke-width:5}
svg.map .rail-edge{stroke:#2563a6;stroke-width:6}
svg.map .rail{stroke:#a9cdf0;stroke-width:2}
svg.map .st-label,svg.map .strip-label,svg.map .lm,svg.map .note,svg.map .credit,svg.map .venue,svg.map .leg-label{paint-order:stroke;stroke-linejoin:round}
svg.map .st-label{fill:#3d4b55;font-size:10px;stroke:#c9e3ec;stroke-width:3px}
svg.map .strip-label{fill:#1f6e30;font-size:11px;font-weight:700;stroke:#fff;stroke-width:3px}
svg.map .shield path{fill:#1d4f91;stroke:#fff;stroke-width:1.5}
svg.map .shield .shield-top{fill:#c8312b;stroke:none}
svg.map .shield text{fill:#fff;font-size:10px;font-weight:700}
svg.map .stn{fill:#e4572e;stroke:#fff;stroke-width:1.5}
svg.map .stn-tag rect{fill:#e4572e}
svg.map .stn-tag text{fill:#fff;font-size:11px;font-weight:700;font-style:italic}
svg.map .lm-dot{fill:#2e8b57;stroke:#fff;stroke-width:1.2}
svg.map .lm{fill:#34424c;font-size:10.5px;stroke:#c9e3ec;stroke-width:3px}
svg.map .sphere{fill:#3f6fb5;stroke:#fff;stroke-width:1.5}
svg.map .sphere-line{fill:none;stroke:#cfe3f7;stroke-width:.8}
svg.map .wheel{fill:none;stroke:#5f6670;stroke-width:1.6}
svg.map .bf{fill:var(--pfg,var(--acc))}
svg.map .bs{fill:var(--pfg,var(--acc));opacity:.7}
svg.map .bt{fill:var(--pbg,#fff);stroke:var(--pfg,var(--acc));stroke-width:.8}
svg.map .bw{fill:var(--pbg,#fff);opacity:.85}
svg.map a .venue{fill:var(--pfg,var(--acc));font-weight:700;text-decoration:underline;stroke:#fff;stroke-width:3.5px}
svg.map .note{fill:#3d4b55;font-size:11px;stroke:#c9e3ec;stroke-width:3px}
svg.map .credit{fill:#5f6670;font-size:9px;stroke:#c9e3ec;stroke-width:2px}
svg.map .bar{stroke:var(--fg);stroke-width:3}
svg.map .compass path{fill:#1d4f91;stroke:#fff;stroke-width:1}
svg.map .compass text{fill:#1d4f91;font-size:12px;font-weight:700}
svg.map .leg{stroke:#34424c;stroke-width:2.2;stroke-dasharray:0 5;stroke-linecap:round}
svg.map .leg-label{fill:var(--fg);font-size:11.5px;font-weight:600;stroke:#fff;stroke-width:4px}
svg.map .leg-km{fill:var(--mut);font-weight:400}
.board-box{max-width:420px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 12px;margin:0 0 12px}
.board-title{font-weight:700;margin:0 0 4px}
table.board{font-size:.9rem;background:none}
table.board th,table.board td{border:0;border-bottom:1px solid var(--line);padding:3px 6px}
table.board th{background:none;color:var(--mut);font-size:.78rem;font-weight:400}
table.board td.bn{color:var(--pfg,var(--fg));font-weight:600}
table.board td.bm{color:var(--acc2);font-weight:700;font-variant-numeric:tabular-nums}
.board-box p.mut{font-size:.8rem;margin:6px 0 0}
a.pl,span.pl{display:inline-block;padding:0 .45em;margin:0 .12em;border-radius:5px;line-height:1.55;font-size:.92em;white-space:nowrap;text-decoration:none;color:var(--fg);background:var(--chip);border:1px solid var(--line)}
a.pl:hover{border-color:currentColor}
a.pl:focus-visible{outline:2px solid var(--acc2);outline-offset:1px}
a.pl-v,span.pl-v{background:var(--pbg,var(--venuebg));border-color:transparent;color:var(--pfg,var(--venuefg));font-weight:600}
a.pl-st,span.pl-st{background:var(--stnbg);border-color:transparent;color:var(--acc2)}
.b-stay{color:var(--ok);font-weight:600}
svg.map .stay{fill:var(--ok);font-size:11px;font-weight:600;text-decoration:none}
.stay-box{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--ok);border-radius:8px;padding:4px 16px 8px;margin:0 0 16px}
.stay-box h3{margin:10px 0 4px}
.stay-box ul{margin:0;padding-left:1.2em}
.stay-box li{margin:4px 0}
nav.toc{font-size:.85rem;margin:0 0 4px}
details.more{margin:4px 0 12px}
details.more summary{cursor:pointer;color:var(--acc2);font-size:.9rem;padding:4px 0}
details.more summary:focus-visible{outline:2px solid var(--acc2);outline-offset:2px}
footer{margin-top:40px;color:var(--mut);font-size:.82rem}
nav.top{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);margin:0 -16px 12px;padding:6px 16px;flex-wrap:nowrap;overflow-x:auto;gap:6px;scrollbar-width:none}
nav.top::-webkit-scrollbar{display:none}
nav.top a,nav.days a,nav.toc a{flex:none;display:inline-block;padding:5px 12px;border-radius:999px;background:var(--chip);border:1px solid var(--line);color:var(--fg);text-decoration:none;white-space:nowrap}
nav.days,nav.toc{gap:6px;margin:0 0 10px}
nav.days a{font-variant-numeric:tabular-nums}
details.cat{margin:0 0 8px;background:var(--card);border:1px solid var(--line);border-radius:10px}
details.cat>summary{cursor:pointer;list-style:none;padding:10px 14px;font-weight:700;display:flex;justify-content:space-between;align-items:center;gap:8px}
details.cat>summary::-webkit-details-marker{display:none}
details.cat>summary::after{content:"＋";color:var(--acc2);font-weight:400}
details.cat[open]>summary::after{content:"−"}
details.cat>summary .n{margin-left:auto;font-weight:400;font-size:.8rem;color:var(--mut)}
details.cat>summary:focus-visible{outline:2px solid var(--acc2);outline-offset:2px}
details.cat>.cards{padding:0 10px 10px}
details.cat .c{background:var(--bg)}
.c p,td{overflow-wrap:anywhere}
@media (max-width:640px){
body{font-size:16px;line-height:1.7}
.wrap{padding:16px 16px 56px}
h1{font-size:1.35rem;line-height:1.4}
h2{font-size:1.15rem;margin:28px 0 10px}
.cards{grid-template-columns:1fr;gap:8px}
.scroll{overflow-x:visible}
table.stack{background:none;font-size:.95rem}
table.stack,table.stack tbody{display:block}
table.stack tr{display:block;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 12px;margin:0 0 8px}
table.stack tr.hd{display:none}
table.stack td{display:block;border:0;padding:2px 0 2px 4.6em;position:relative;min-height:1.7em}
table.stack td::before{content:attr(data-l);position:absolute;left:0;top:4px;width:4.2em;color:var(--mut);font-size:.76rem;font-weight:400;line-height:1.5}
table.stack td.nil{display:none}
table.stack td:first-child{font-weight:700}
table.stack td.tm{white-space:normal}
.mapwrap{margin:0 -16px 12px;padding:0 16px}
a.pl,span.pl{white-space:normal}
}
"""


def h(value: Any) -> str:
    return escape("" if value is None else str(value), quote=True)


def link(url: str, text: str) -> str:
    return f'<a href="{h(url)}" rel="noopener">{h(text)}</a>'


def day_label(day: str) -> str:
    value = date.fromisoformat(day)
    return f"{value.month}/{value.day}（{WEEKDAYS[value.weekday()]}）"


def clock(start: datetime | None, end: datetime | None, zone) -> str:
    if start is None:
        return "時刻未定"
    text = start.astimezone(zone).strftime("%H:%M")
    return text + ("–" + end.astimezone(zone).strftime("%H:%M") if end else "")


def validate_guide(guide: Any) -> dict[str, Any]:
    """Light schema check: every displayed fact needs a source URL and a year."""
    errors: list[str] = []
    if not isinstance(guide, dict) or not valid_date(guide.get("checked_on")):
        raise ValidationError("guide: checked_on (YYYY-MM-DD) を持つオブジェクトが必要です")
    shapes = {
        "venues": ("id", "name", "role_ja"), "transport": ("id", "title_ja", "body_ja"),
        "walk_times": ("from", "to"), "tips": ("id", "category", "title_ja", "body_ja"),
        "links": ("title", "url", "why_ja"), "day_flow": ("time", "what_ja"),
    }
    for collection, fields in shapes.items():
        entries = guide.get(collection, [])
        if not isinstance(entries, list):
            errors.append(f"guide.{collection}: 配列が必要です")
            continue
        for index, entry in enumerate(entries):
            label = f"guide.{collection}[{index}]"
            if not isinstance(entry, dict):
                errors.append(f"{label}: JSON オブジェクトが必要です")
                continue
            for name in fields:
                if not is_text(entry.get(name)):
                    errors.append(f"{label}.{name}: 空でない文字列が必要です")
            urls = entry.get("sources") if collection == "tips" else [entry.get("url" if collection == "links" else "source")]
            if not isinstance(urls, list) or (not urls and entry.get("origin") != "handover"):
                errors.append(f"{label}: 出典 URL が必要です")
                urls = []
            for url in urls:
                try:
                    validate_url(url, f"{label} 出典")
                except ValidationError as exc:
                    errors.append(str(exc))
            if collection != "links" and entry.get("year") is not None and type(entry.get("year")) is not int:
                errors.append(f"{label}.year: 整数か null が必要です")
            if collection == "tips" and entry.get("category") not in TIP_CATEGORIES:
                errors.append(f"{label}.category: {' / '.join(TIP_CATEGORIES)} のいずれかが必要です")
    for index, plan in enumerate(guide.get("plans", [])):
        label = f"guide.plans[{index}]"
        if not (isinstance(plan, dict) and is_text(plan.get("title_ja"))):
            errors.append(f"{label}.title_ja: 空でない文字列が必要です")
            continue
        try:
            if parse_time(plan.get("starts_at"), f"{label}.starts_at") is None:
                errors.append(f"{label}.starts_at: 時刻が必要です")
            parse_time(plan.get("ends_at"), f"{label}.ends_at")
        except ValidationError as exc:
            errors.append(str(exc))
    stay = guide.get("stay")
    if stay is not None and not (isinstance(stay, dict) and is_text(stay.get("venue"))
                                 and all(is_text(p) for p in stay.get("points_ja", []))):
        errors.append("guide.stay: venue（会場 id）と points_ja（文字列の配列）が必要です")
    for index, street in enumerate(guide.get("map_streets", [])):
        label = f"guide.map_streets[{index}]"
        pts = street.get("points") if isinstance(street, dict) else None
        if not (isinstance(street, dict) and is_text(street.get("name")) and street.get("kind") in STREET_KINDS
                and isinstance(pts, list) and len(pts) >= 2
                and all(isinstance(q, list) and len(q) == 2 and all(isinstance(c, (int, float)) for c in q) for q in pts)
                and all(isinstance(street.get(k, 0), (int, float)) for k in ("label_at", "label_dy"))):
            errors.append(f"{label}: name、kind（{' / '.join(STREET_KINDS)}）、2点以上の points（[緯度, 経度]）、"
                          "数値の label_at / label_dy が必要です")
            continue
        try:
            validate_url(street.get("source"), f"{label} 出典")
        except ValidationError as exc:
            errors.append(str(exc))
    line = guide.get("monorail")
    if line is not None:
        stations, gaps = line.get("stations"), line.get("minutes")
        if not (isinstance(stations, list) and isinstance(gaps, list) and len(gaps) == len(stations) - 1
                and all(type(m) is int and m > 0 for m in gaps)):
            errors.append("guide.monorail: stations と、その間の minutes（正の整数、駅数 −1 個）が必要です")
        try:
            validate_url(line.get("source"), "guide.monorail 出典")
        except ValidationError as exc:
            errors.append(str(exc))
    if errors:
        raise ValidationError("\n".join(errors))
    return guide


def merge_guides(public: Any, private: Any) -> dict[str, Any]:
    """Append the gitignored overlay (company-internal handover notes) to the public guide."""
    guide = validate_guide(public)
    if private is None:
        return guide
    private = validate_guide(private)
    merged = dict(guide)
    for collection in ("venues", "transport", "walk_times", "tips", "links", "day_flow", "map_points"):
        merged[collection] = list(guide.get(collection, [])) + list(private.get(collection, []))
    if private.get("stay"):
        merged["stay"] = private["stay"]
    # Personal plans (invitations, free time) live only in the overlay. build_shared shows only the
    # plans flagged "shared": true (e.g. shows booked with travel companions), and only their public_note_ja.
    # "booked": true marks a reservation made (meals); its status reads 予約済み on both pages.
    merged["plans"] = list(private.get("plans", []))
    return merged


OFFICIAL_HOSTS = ("aws.amazon.com", "awsevents.com")


def is_official(urls: list[str]) -> bool:
    hosts = [urlparse(u).hostname or "" for u in urls if u]
    return bool(hosts) and all(any(host == o or host.endswith("." + o) for o in OFFICIAL_HOSTS) for host in hosts)


def year_badge(year: Any, current: int, sources: Any = None) -> str:
    """'公式' only when every source is an AWS page; blogs and news of the same year stay '年の情報'."""
    if year is None:
        return '<span class="badge">年不明</span>'
    urls = [sources] if isinstance(sources, str) else list(sources or [])
    if year == current and is_official(urls):
        return f'<span class="badge b-ok">{year}公式</span>'
    return f'<span class="badge">{h(year)}年の情報</span>'


TABLE = re.compile(r"<table>(.*?)</table>", re.S)
EMPTY_CELL = re.compile(r"\s*(—|<span class=\"mut\">—</span>)?\s*")


def stackable(html: str) -> str:
    """Label every cell with its column header so that a phone can show each row as a card (CSS only)."""
    def convert(match: re.Match) -> str:
        rows = match.group(1).split("<tr>")
        heads = [re.sub(r"<[^>]+>", "", cell) for cell in re.findall(r"<th>(.*?)</th>", rows[1], re.S)] if len(rows) > 1 else []
        if not heads:
            return match.group(0)
        out = [rows[0], rows[1].replace("</tr>", "", 1)]
        for row in rows[2:]:
            cells = re.split(r"(<td[^>]*>)", row)
            if (len(cells) - 1) // 2 != len(heads):
                return match.group(0)
            for i, head in enumerate(heads):
                tag, content = cells[1 + 2 * i], cells[2 + 2 * i].split("</td>")[0]
                nil = EMPTY_CELL.fullmatch(content) is not None
                classes = re.search(r'class="([^"]*)"', tag)
                names = ((classes.group(1) + " ") if classes else "") + ("nil" if nil else "")
                attr = f' class="{names.strip()}"' if names.strip() else ""
                cells[1 + 2 * i] = f'<td{attr} data-l="{h(head)}">'
            out.append("".join(cells))
        return '<table class="stack"><tr class="hd">' + out[1] + "</tr>" + "".join("<tr>" + row for row in out[2:]) + "</table>"
    return TABLE.sub(convert, html)


def page(title: str, head_meta: str, body: str) -> str:
    body = stackable(body)
    return (
        "<!doctype html>\n<html lang=\"ja\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "<meta http-equiv=\"content-security-policy\" content=\"script-src 'none'\">\n"
        f"<title>{h(title)}</title>\n{head_meta}<style>{CSS}{VENUE_CSS}\n</style>\n</head>\n"
        f"<body><div class=\"wrap\">\n{body}\n</div></body>\n</html>\n"
    )


def maps_url(venue: dict[str, Any]) -> str:
    query = venue.get("maps_query") or f'{venue["name"]}, Las Vegas, NV'
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(query)


PLACE_CLASSES = {"venue": "pl pl-v", "station": "pl pl-st"}


def place_index(guide: dict[str, Any] | None) -> list[tuple[str, str, str]]:
    """(text, css class, Google Maps URL) for every place name, longest first."""
    if not guide:
        return []
    found: dict[str, tuple[str, str, str]] = {}
    def add(names, kind, entry):
        url = maps_url(entry)
        for name in names:
            if name and name not in found:
                base, _, color = (kind or "").partition(" ")
                found[name] = (name, (PLACE_CLASSES.get(base, "pl") + f" {color}").strip(), url)
    for venue in guide.get("venues", []):
        color = venue.get("color")
        kind = f"venue c-{color}" if color in VENUE_COLORS else "venue"
        add([venue["name"], *venue.get("aliases", [])], kind, venue)
    for point in guide.get("map_points", []):
        if point.get("kind") == "monorail":
            query = {"name": point["name"], "maps_query": f'{point["name"]} Station, Las Vegas Monorail'}
            add([f'{n}駅' for n in (point["name"], *point.get("aliases", []))], "station", query)
    for place in guide.get("places", []):
        add([place["name"], *place.get("aliases", [])], place.get("kind"), place)
    return sorted(found.values(), key=lambda p: -len(p[0]))


def rich(text: Any, places: list[tuple[str, str, str]]) -> str:
    """Escape text and turn each known place name into a sticker linking to Google Maps."""
    text = str(text)
    if not places:
        return h(text)
    lookup = {name: (cls, url) for name, cls, url in places}
    pattern = re.compile("(?<![A-Za-z0-9])(" + "|".join(re.escape(name) for name, _, _ in places) + ")(?![A-Za-z0-9])")
    out, last = [], 0
    for match in pattern.finditer(text):
        cls, url = lookup[match.group(1)]
        out.append(h(text[last:match.start()]))
        out.append(f'<a class="{cls}" href="{h(url)}" rel="noopener">{h(match.group(1))}</a>')
        last = match.end()
    out.append(h(text[last:]))
    return "".join(out)


def has_point(entry: dict[str, Any]) -> bool:
    return isinstance(entry.get("lat"), (int, float)) and isinstance(entry.get("lon"), (int, float))


def meters(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Equirectangular distance; accurate to well under 1% across the Strip."""
    lat0 = math.radians((a["lat"] + b["lat"]) / 2)
    dx = (b["lon"] - a["lon"]) * 111320 * math.cos(lat0)
    dy = (b["lat"] - a["lat"]) * 110574
    return math.hypot(dx, dy)


def walk_minutes(distance: float) -> int:
    """Straight line x1.3 detour at 75 m/min; casinos add indoor walking on top."""
    return max(1, round(distance * 1.3 / 75))


MAP_WIDTH, MAP_MAX_HEIGHT = 600, 900
STREET_KINDS = ("street", "freeway", "strip", "monorail")


def map_frame(guide: dict[str, Any], venues: list[dict[str, Any]]) -> dict[str, float]:
    frame = guide.get("map_frame")
    if isinstance(frame, dict) and all(isinstance(frame.get(k), (int, float)) for k in ("north", "south", "east", "west")):
        return frame
    return {"north": max(v["lat"] for v in venues) + 0.002, "south": min(v["lat"] for v in venues) - 0.002,
            "east": max(v["lon"] for v in venues) + 0.004, "west": min(v["lon"] for v in venues) - 0.004}


def text_width(text: str, size: float) -> float:
    """Rough rendered width: narrow ASCII, full-width CJK."""
    return sum(size * (0.62 if ord(c) < 128 else 1.0) for c in text)


def along(line: list[tuple[float, float]], fraction: float) -> tuple[float, float, float]:
    """Point and readable angle (degrees) at a fraction of a polyline's length."""
    segments = [(a, b, math.dist(a, b)) for a, b in zip(line, line[1:])]
    target = sum(d for _, _, d in segments) * fraction
    for (ax, ay), (bx, by), d in segments:
        if target <= d or (bx, by) == line[-1]:
            t = min(target / d, 1) if d else 0
            angle = math.degrees(math.atan2(by - ay, bx - ax))
            if angle > 90:
                angle -= 180
            elif angle <= -90:
                angle += 180
            return ax + (bx - ax) * t, ay + (by - ay) * t, angle
        target -= d
    return line[0][0], line[0][1], 0.0


def clip_runs(line: list[tuple[float, float]], width: float, height: float) -> list[list[tuple[float, float]]]:
    """Pieces of a polyline inside the 0..width x 0..height box (Liang-Barsky per segment)."""
    runs: list[list[tuple[float, float]]] = []
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        t0, t1, dx, dy = 0.0, 1.0, bx - ax, by - ay
        for p_, q_ in ((-dx, ax), (dx, width - ax), (-dy, ay), (dy, height - ay)):
            if p_ == 0:
                if q_ < 0:
                    t0, t1 = 1.0, 0.0
                continue
            t = q_ / p_
            if p_ < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if t0 > t1:
            continue
        start, end = (ax + t0 * dx, ay + t0 * dy), (ax + t1 * dx, ay + t1 * dy)
        if runs and runs[-1][-1] == start:
            runs[-1].append(end)
        else:
            runs.append([start, end])
    return runs


def building(x: float, y: float) -> str:
    """A small isometric block standing on (x, y)."""
    windows = "".join(f'<rect class="bw" x="{x - 7 + 4.5 * c:.1f}" y="{y - 10 + 5 * r:.1f}" width="2.6" height="3"/>'
                      for r in range(3) for c in range(3))
    return (f'<path class="bt" d="M{x - 9:.1f},{y - 13:.1f}l6,-5h14l-6,5z"/>'
            f'<path class="bs" d="M{x + 5:.1f},{y - 13:.1f}l6,-5v17l-6,5z"/>'
            f'<rect class="bf" x="{x - 9:.1f}" y="{y - 13:.1f}" width="14" height="18"/>{windows}')


def landmark_icon(kind: Any, x: float, y: float) -> str:
    if kind == "sphere":
        return (f'<circle class="sphere" cx="{x:.1f}" cy="{y:.1f}" r="8"/>'
                f'<ellipse class="sphere-line" cx="{x:.1f}" cy="{y:.1f}" rx="3.5" ry="8"/>'
                f'<line class="sphere-line" x1="{x - 8:.1f}" y1="{y:.1f}" x2="{x + 8:.1f}" y2="{y:.1f}"/>')
    if kind == "wheel":
        return (f'<circle class="wheel" cx="{x:.1f}" cy="{y:.1f}" r="6"/>'
                f'<circle class="lm-dot" cx="{x:.1f}" cy="{y:.1f}" r="1.6"/>')
    return f'<circle class="lm-dot" cx="{x:.1f}" cy="{y:.1f}" r="3.5"/>'


def venue_map(guide: dict[str, Any]) -> str:
    """To-scale map in the style of the monorail station boards: streets, the Strip, the monorail with
    station tags, venues as small buildings (linked to Google Maps), landmarks, walking legs, scale bar."""
    venues = [v for v in guide.get("venues", []) if has_point(v)]
    if len(venues) < 2:
        return ""
    frame = map_frame(guide, venues)
    points = [p for p in guide.get("map_points", []) if has_point(p)]
    lat0 = math.radians((frame["north"] + frame["south"]) / 2)
    def project(lat, lon):
        return lon * 111320 * math.cos(lat0), -lat * 110574
    (x0, y0), (x1, y1) = project(frame["north"], frame["west"]), project(frame["south"], frame["east"])
    scale = min(MAP_WIDTH / ((x1 - x0) or 1), MAP_MAX_HEIGHT / ((y1 - y0) or 1))
    width, height = MAP_WIDTH, round((y1 - y0) * scale)
    left = (width - (x1 - x0) * scale) / 2
    def at(lat, lon):
        px, py = project(lat, lon)
        return left + (px - x0) * scale, (py - y0) * scale
    def xy(entry):
        return at(entry["lat"], entry["lon"])
    def inside(lat, lon):
        return frame["south"] <= lat <= frame["north"] and frame["west"] <= lon <= frame["east"]
    def path(line):
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in line)
    streets = [s for s in guide.get("map_streets", []) if s.get("kind") in STREET_KINDS]
    parts = [f'<svg class="map" viewBox="0 0 {width} {height}" role="img" aria-label="会場の位置（縮尺あり）">',
             f'<defs><clipPath id="mapclip"><rect width="{width}" height="{height}"/></clipPath></defs>',
             f'<rect class="land" width="{width}" height="{height}"/><g clip-path="url(#mapclip)">']
    order = {"street": 0, "freeway": 1, "strip": 2, "monorail": 3}
    for street in sorted(streets, key=lambda s: order[s["kind"]]):
        line = path(at(lat, lon) for lat, lon in street["points"])
        kind = street["kind"]
        if kind == "street":
            parts.append(f'<polyline class="st" points="{line}"/>')
        elif kind == "freeway":
            parts.append(f'<polyline class="fwy-edge" points="{line}"/><polyline class="fwy" points="{line}"/>')
        elif kind == "strip":
            parts.append(f'<polyline class="strip-edge" points="{line}"/><polyline class="strip" points="{line}"/>')
        else:
            parts.append(f'<polyline class="rail-edge" points="{line}"/><polyline class="rail" points="{line}"/>')
    rail = [(xy(p), p) for p in points if p.get("kind") == "monorail" and inside(p["lat"], p["lon"])]
    if len(rail) >= 2 and not any(s["kind"] == "monorail" for s in streets):
        line = path(q for q, _ in sorted(rail, key=lambda r: r[0][1]))
        parts.append(f'<polyline class="rail-edge" points="{line}"/><polyline class="rail" points="{line}"/>')
    parts.append("</g>")
    for street in streets:
        runs = clip_runs([at(lat, lon) for lat, lon in street["points"]], width, height)
        if not runs or street["kind"] == "monorail":
            continue
        shown = max(runs, key=lambda run: sum(math.dist(a, b) for a, b in zip(run, run[1:])))
        x, y, angle = along(shown, street.get("label_at", 0.5))
        if street["kind"] == "freeway":
            number = street["name"].rpartition("-")[2]
            parts.append(f'<g class="shield" transform="translate({x:.1f},{y:.1f})">'
                         f'<path d="M-11,-11h22v9q0,10-11,14q-11-4-11-14z"/><path class="shield-top" d="M-11,-11h22v5h-22z"/>'
                         f'<text y="5" text-anchor="middle">{h(number)}</text></g>')
            continue
        label = "Las Vegas Blvd（ストリップ）" if street["kind"] == "strip" else street["name"]
        cls = "strip-label" if street["kind"] == "strip" else "st-label"
        parts.append(f'<text class="{cls}" transform="translate({x:.1f},{y:.1f}) rotate({angle:.1f})" '
                     f'y="{float(street.get("label_dy", -5)):.1f}" text-anchor="middle">{h(label)}</text>')
    by_id = {v["id"]: v for v in venues}
    stay_id = (guide.get("stay") or {}).get("venue")
    for leg in guide.get("map_legs", []):
        a, b = by_id.get(leg["from"]), by_id.get(leg["to"])
        if not a or not b:
            continue
        (ax, ay), (bx, by) = xy(a), xy(b)
        d = meters(a, b)
        mx, my = (ax + bx) / 2 + leg.get("dx", 10), (ay + by) / 2 + leg.get("dy", 0)
        anchor = "end" if leg.get("dx", 10) < 0 else "start"
        parts.append(f'<line class="leg" x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}"/>'
                     f'<text class="leg-label" x="{mx:.1f}" y="{my:.1f}" text-anchor="{anchor}">'
                     f'徒歩{walk_minutes(d)}分<tspan class="leg-km"> {d / 1000:.1f}km</tspan></text>')
    for point in points:
        if point.get("kind") != "landmark" or not inside(point["lat"], point["lon"]):
            continue
        x, y = xy(point)
        west = point.get("label_side") == "left"
        gap = 11 if point.get("icon") in ("sphere", "wheel") else 6
        tx, ty = (x - gap if west else x + gap), y + 4 + point.get("label_dy", 0)
        parts.append(f'<g class="lmk">{landmark_icon(point.get("icon"), x, y)}'
                     f'<text class="lm" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{"end" if west else "start"}">{h(point["name"])}</text></g>')
    for (x, y), station in rail:
        west = station.get("label_side") == "left"
        label = f'{station["name"]}駅'
        tw = text_width(label, 11) + 12
        tx = x - 9 - tw if west else x + 9
        ty = y - 9 + station.get("label_dy", 0)
        query = {"name": station["name"], "maps_query": station.get("maps_query") or f'{station["name"]} Station, Las Vegas Monorail'}
        parts.append(f'<a href="{h(maps_url(query))}" target="_blank" rel="noopener">'
                     f'<rect class="stn" x="{x - 5:.1f}" y="{y - 5:.1f}" width="10" height="10"/>'
                     f'<g class="stn-tag"><rect x="{tx:.1f}" y="{ty:.1f}" width="{tw:.1f}" height="18" rx="2"/>'
                     f'<text x="{tx + 6:.1f}" y="{ty + 13:.1f}">{h(label)}</text></g></a>')
    for venue in venues:
        x, y = xy(venue)
        west = venue.get("label_side") == "left"
        anchor, tx = ("end", x - 13) if west else ("start", x + 15)
        ty = y - 2 + venue.get("label_dy", 0)
        tone = f' class="c-{venue["color"]}"' if venue.get("color") in VENUE_COLORS else ""
        stay = '<tspan class="stay"> 宿泊先</tspan>' if venue["id"] == stay_id else ""
        parts.append(f'<a{tone} href="{h(maps_url(venue))}" target="_blank" rel="noopener">{building(x, y)}'
                     f'<text class="venue" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{h(venue["name"])}{stay}</text></a>')
    bar = 500 * scale
    cx, cy = width - 40, height - 74
    parts.append(f'<g class="bar-box"><line class="bar" x1="16" y1="{height - 18}" x2="{16 + bar:.1f}" y2="{height - 18}"/>'
                 f'<text class="note" x="16" y="{height - 26}">500m（徒歩約7〜9分）</text></g>'
                 f'<g class="compass"><path d="M{cx},{cy - 22}l5,17l17,5l-17,5l-5,17l-5,-17l-17,-5l17,-5z"/>'
                 f'<text x="{cx}" y="{cy - 26}" text-anchor="middle">N</text></g>')
    airport = next((p for p in points if p.get("kind") == "airport"), None)
    if airport:
        nearest = min(venues, key=lambda v: meters(v, airport))
        parts.append(f'<text class="note" x="{width - 12}" y="{height - 26}" text-anchor="end">'
                     f'↘ 空港（LAS）は{h(nearest["name"])}から約{meters(nearest, airport) / 1000:.1f}km</text>')
    if streets:
        parts.append(f'<text class="credit" x="{width - 12}" y="{height - 10}" text-anchor="end">道路と線路: © OpenStreetMap contributors</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def time_board(guide: dict[str, Any]) -> str:
    """Monorail and walking minutes from the hotel (or the far venue) to every other venue."""
    venues = [v for v in guide.get("venues", []) if has_point(v)]
    by_id = {v["id"]: v for v in venues}
    stay_id = (guide.get("stay") or {}).get("venue")
    hub = by_id.get(stay_id) or by_id.get((guide.get("map_board") or {}).get("to"))
    if not hub:
        return ""
    wait = (guide.get("monorail") or {}).get("headway_max", 0)
    rows = []
    for v in sorted((v for v in venues if v is not hub), key=lambda v: -v["lat"]):
        trip = monorail_trip(guide, v, hub)
        mono = f"{trip[0]}〜{trip[0] + wait}分" if trip else "—"
        tone = f' c-{v["color"]}' if v.get("color") in VENUE_COLORS else ""
        rows.append(f'<tr><td class="bn{tone}">{h(v["name"])}</td><td class="bm">{mono}</td>'
                    f'<td class="tm">{walk_minutes(meters(v, hub))}分</td></tr>')
    title = f'{h(hub["name"])}{"（宿泊先）から" if hub["id"] == stay_id else "まで"}'
    return (f'<div class="board-box"><p class="board-title">{title}</p><table class="board">'
            '<tr><th>会場</th><th>モノレール</th><th>徒歩</th></tr>' + "".join(rows) + '</table>'
            '<p class="mut">シャトル: 2026年の路線と時刻は未公表。モノレールは電車待ち込み。館内の移動は別。</p></div>')


def monorail_trip(guide: dict[str, Any], a: dict[str, Any], b: dict[str, Any]) -> tuple[int, str, str] | None:
    """Fastest walk-ride-walk over every station pair, excluding the wait for a train."""
    line = guide.get("monorail")
    points = {p["id"]: p for p in guide.get("map_points", []) if has_point(p)}
    if not line or not all(s in points for s in line["stations"]):
        return None
    order, gaps = line["stations"], line["minutes"]
    best = None
    for i, s in enumerate(order):
        for j, t in enumerate(order):
            if i == j:
                continue
            lo, hi = sorted((i, j))
            total = walk_minutes(meters(a, points[s])) + sum(gaps[lo:hi]) + walk_minutes(meters(points[t], b))
            if best is None or total < best[0]:
                best = (total, points[s]["name"], points[t]["name"])
    return best


def distance_table(guide: dict[str, Any]) -> str:
    venues = [v for v in guide.get("venues", []) if has_point(v)]
    if len(venues) < 2:
        return ""
    places = place_index(guide)
    line = guide.get("monorail") or {}
    wait = line.get("headway_max", 0)
    rows = ['<div class="scroll"><table><tr><th>区間</th><th>直線</th><th>徒歩</th>'
            '<th>モノレール</th><th>シャトル</th><th>目安の手段</th></tr>']
    for i, a in enumerate(venues):
        for b in venues[i + 1:]:
            d = meters(a, b)
            walk = walk_minutes(d)
            trip = monorail_trip(guide, a, b)
            faster = trip is not None and trip[0] + wait / 2 < walk
            if faster:
                mono = (f"約{trip[0]}〜{trip[0] + wait}分"
                        f'<br><span class="mut">{h(trip[1])}駅→{h(trip[2])}駅</span>')
            else:
                mono = '<span class="mut">徒歩の方が早い</span>'
            far = walk > 25
            shuttle = "路線・所要は未公表" if far else '<span class="mut">—</span>'
            if not far:
                pick = "徒歩"
            elif faster:
                pick = "モノレール / シャトル"
            else:
                pick = "徒歩（シャトルは路線次第）"
            rows.append(f"<tr><td>{rich(a['name'], places)} ↔ {rich(b['name'], places)}</td><td class=\"tm\">{d / 1000:.1f}km</td>"
                        f'<td class="tm">約{walk}分</td><td class="tm">{mono}</td><td>{shuttle}</td><td>{pick}</td></tr>')
    rows.append("</table></div>")
    return "\n".join(rows)


def build_shared(events: dict[str, Any], guide: dict[str, Any], built_on: str) -> str:
    """General info only: no session IDs, no intents, no personal notes."""
    zone = timezone(events["timezone"], "timezone")
    year = 2026
    places = place_index(guide)
    kinds = {p.get("kind") for p in guide.get("plans", []) if p.get("shared") is True}
    shared_kinds = "".join(f"「{label}」" for kind, (_, label, _) in PLAN_KINDS.items() if kind in kinds)
    nav = "".join(f'<a href="#{a}">{t}</a>' for a, t in
                  (("events", "日別イベント"), ("day", "1日の流れ"), ("map", "会場マップ"), ("move", "移動"), ("tips", "Tips"), ("links", "リンク")))
    body = [
        "<h1>AWS re:Invent 2026 現地ガイド</h1>",
        f'<p class="lead">ラスベガスで2026-11-30〜12-04に開催（受付は11/29から）。時刻はすべて現地時間（PST、UTC−8）。最終更新は{h(built_on)}。</p>',
        f'<nav class="top">{nav}</nav>',
        '<div class="note">公式発表前の項目は「未確認」と書いています。'
        '過去年の情報には年を付けました。2026年は変わることがあるので、最終確認は公式ページと公式アプリで行ってください。</div>',
        '<h2 id="events">日別イベント</h2>',
        f'<p class="mut">確認日は{h(events["checked_on"])}。セッション以外の全体イベントです。'
        + (f'種類が{shared_kinds}の行は、同行メンバーで行くことが決まっているものです（公式イベントではありません）。'
           if shared_kinds else "") + '</p>',
    ]
    by_day: dict[str | None, list[dict[str, Any]]] = {}
    for entry in events["events"]:
        by_day.setdefault(entry["date"], []).append(entry)
    for plan in guide.get("plans", []):
        if plan.get("shared") is True:
            start = parse_time(plan["starts_at"], "starts_at")
            by_day.setdefault(start.astimezone(zone).date().isoformat(), []).append(
                {"id": plan["title_ja"], "title": None, "title_ja": plan["title_ja"], "url": plan.get("url"),
                 "starts_at": plan["starts_at"], "ends_at": plan.get("ends_at"), "venue": plan.get("venue"),
                 "public_note_ja": plan.get("public_note_ja"), "plan": PLAN_KINDS.get(plan.get("kind"), PLAN_KINDS[None])[1],
                 "registration": "予約済み" if plan.get("booked") is True else "チケット要"})
    days = sorted(by_day, key=lambda d: d or "9999")
    body.append('<nav class="days">' + "".join(
        f'<a href="#d-{h(day or "tbd")}">{h(day_label(day).replace("（", " ").replace("）", "") if day else "日付未定")}</a>' for day in days) + "</nav>")
    for day in days:
        body.append(f"<h3 id=\"d-{h(day or 'tbd')}\">{h(day_label(day) if day else '日付未定')}</h3>")
        body.append('<div class="scroll"><table><tr><th>時間</th><th>イベント</th><th>種類</th><th>会場</th><th>登録</th><th>メモ</th></tr>')
        def order(entry):
            start = parse_time(entry["starts_at"], "starts_at")
            return (start is None, start.timestamp() if start else 0, entry["id"])
        for entry in sorted(by_day[day], key=order):
            start = parse_time(entry["starts_at"], "starts_at")
            end = parse_time(entry["ends_at"], "ends_at")
            title = link(entry["url"], entry["title_ja"] or entry["title"]) if is_text(entry["url"]) else h(entry["title_ja"])
            if entry["title_ja"] and entry["title"]:
                title += f'<br><span class="en">{h(entry["title"])}</span>'
            kind = entry["plan"] if "plan" in entry else EVENT_CATEGORIES[entry["category"]]
            registration = entry["registration"] if "plan" in entry else EVENT_REGISTRATION[entry["registration"]]
            body.append(
                f'<tr><td class="tm">{h(clock(start, end, zone))}</td><td>{title}</td>'
                f'<td>{h(kind)}</td><td>{rich(entry["venue"] or "未確認", places)}</td>'
                f'<td>{h(registration)}</td><td>{rich(entry.get("public_note_ja") or "—", places)}</td></tr>'
            )
        body.append("</table></div>")
    if guide.get("day_flow"):
        body.append('<h2 id="day">1日の流れ（例）</h2><div class="scroll"><table><tr><th>時刻</th><th>内容</th><th>出典</th></tr>')
        for step in guide["day_flow"]:
            body.append(f'<tr><td class="tm">{h(step["time"])}</td><td>{rich(step["what_ja"], places)}</td>'
                        f'<td>{year_badge(step.get("year"), year, step.get("source"))} {link(step["source"], "出典")}</td></tr>')
        body.append("</table></div>")
    body.append('<h2 id="map">会場マップ</h2>')
    body.append('<p class="mut">緯度経度から描いた縮尺付きの図です。点線は歩ける区間で、徒歩の分数を添えています。'
                '離れたMGM Grandへの時間は地図の下の表にまとめました。会場名と駅名（赤い札）を押すとGoogleマップが開きます。'
                '時間は直線距離の1.3倍を分速75mで割った推定です。ホテルの入口から会場の部屋までの移動（5〜15分）は含みません。'
                'シャトル乗り場は2026年の場所が未公表のため、図にはまだ入れていません。</p>')
    body.append(f'<div class="mapwrap">{venue_map(guide)}</div>{time_board(guide)}')
    line = guide.get("monorail")
    if line:
        body.append(f'<p class="mut">モノレール: 駅間1〜4分、全線約15分、{line["headway_min"]}〜{line["headway_max"]}分間隔。'
                    f'{year_badge(line.get("year"), year, line.get("source"))} <span class="src">{link(line["source"], "出典")}</span></p>')
    example = guide.get("shuttle_example")
    if example:
        body.append(f'<p class="mut">シャトル: 2026年の路線・所要時間は未公表（「秋に公開予定」）。参考に、{rich(example["note_ja"], places)} '
                    f'{year_badge(example.get("year"), year, example.get("source"))} <span class="src">{link(example["source"], "出典")}</span></p>')
    body.append('<details class="more"><summary>全15区間の距離と時間を表で見る</summary>'
                '<p class="mut">モノレールは「最寄り駅までの徒歩＋公式の駅間所要時間＋駅から会場までの徒歩」で、幅は電車待ち（0〜最大の運行間隔）です。</p>')
    body.append(distance_table(guide))
    body.append('</details>')
    if guide.get("venues"):
        body.append('<div class="scroll"><table><tr><th>会場</th><th>主な用途</th><th>年</th></tr>')
        for venue in guide["venues"]:
            stay_badge = ' <span class="badge b-stay">宿泊先</span>' if venue["id"] == (guide.get("stay") or {}).get("venue") else ""
            body.append(f'<tr><td>{rich(venue["name"], places)}{stay_badge}<br><span class="src">{link(venue["source"], "出典")}</span></td>'
                        f'<td>{rich(venue["role_ja"], places)}</td><td>{year_badge(venue.get("year"), year, venue.get("source"))}</td></tr>')
        body.append("</table></div>")
    body.append('<h2 id="move">移動</h2>')
    stay = guide.get("stay")
    stay_venue = next((v for v in guide.get("venues", []) if v["id"] == (stay or {}).get("venue")), None)
    if stay and stay_venue:
        body.append(f'<div class="stay-box"><h3>宿泊先{rich(stay_venue["name"], places)}からの動き方</h3><ul>')
        body.extend(f"<li>{rich(point, places)}</li>" for point in stay.get("points_ja", []))
        body.append("</ul></div>")
    body.append('<div class="cards">')
    for item in guide.get("transport", []):
        body.append(f'<div class="c"><h4>{rich(item["title_ja"], places)} {year_badge(item.get("year"), year, item.get("source"))}</h4>'
                    f'<p>{rich(item["body_ja"], places)}</p><div class="src">{link(item["source"], "出典")}</div></div>')
    body.append("</div>")
    names = {v["id"]: v["name"] for v in guide.get("venues", [])}
    if guide.get("walk_times"):
        body.append('<h3>会場間の所要時間（目安）</h3><div class="scroll"><table><tr><th>区間</th><th>手段</th><th>目安</th><th>メモ</th><th>年</th></tr>')
        for walk in guide["walk_times"]:
            minutes = f'{walk["minutes"]}分' if walk.get("minutes") is not None else "未確認"
            mode = {"walk": "徒歩", "shuttle": "シャトル", "monorail": "モノレール"}.get(walk.get("mode"), walk.get("mode") or "—")
            body.append(f'<tr><td>{rich(names.get(walk["from"], walk["from"]), places)} ↔ {rich(names.get(walk["to"], walk["to"]), places)}</td>'
                        f'<td>{h(mode)}</td><td class="tm">{h(minutes)}</td><td>{rich(walk.get("note_ja") or "—", places)} '
                        f'<span class="src">{link(walk["source"], "出典")}</span></td><td>{year_badge(walk.get("year"), year, walk.get("source"))}</td></tr>')
        body.append("</table></div>")
    body.append('<h2 id="tips">Tips</h2>'
                '<p class="mut">過去の参加レポートと、JTBの事前説明会資料（2026年11月）の要点をまとめました。項目名を押すと開きます。出典を開くと元の記事を読めます。</p>')
    tips = guide.get("tips", [])
    used = [c for c in TIP_CATEGORIES if any(t["category"] == c for t in tips)]
    body.append('<nav class="toc">' + "".join(f'<a href="#tip-{i}">{h(c)}</a>' for i, c in enumerate(used)) + "</nav>")
    for i, category in enumerate(used):
        selected = [t for t in tips if t["category"] == category]
        body.append(f'<details class="cat" id="tip-{i}"><summary>{h(category)}<span class="n">{len(selected)}件</span></summary><div class="cards">')
        for tip in selected:
            sources = " ".join(link(url, f"出典{i + 1}") for i, url in enumerate(tip["sources"]))
            if tip.get("origin") == "handover":
                sources = '<span class="badge b-ev">社内の引き継ぎ</span> ' + sources
            body.append(f'<div class="c"><h4>{rich(tip["title_ja"], places)}</h4><p>{rich(tip["body_ja"], places)}</p>'
                        f'<div class="src">{year_badge(tip.get("year"), year, tip.get("sources"))} {sources}</div></div>')
        body.append("</div></details>")
    body.append('<h2 id="links">リンク</h2><ul>')
    for item in guide.get("links", []):
        body.append(f'<li>{link(item["url"], item["title"])}: {rich(item["why_ja"], places)}</li>')
    for source in events["sources"]:
        body.append(f'<li>{link(source["url"], source["label_ja"])}</li>')
    body.append("</ul>")
    body.append(f'<footer>ガイド情報の確認日は{h(guide["checked_on"])}、イベント情報の確認日は{h(events["checked_on"])}。'
                "公式ページの説明文は転載せず、要点を自分の言葉でまとめています。</footer>")
    meta = '<meta name="summary" content="re:Invent 2026の日別イベント・会場・移動・過去参加者のTips">\n'
    return page("re:Invent 2026 現地ガイド", meta, "\n".join(body))


def prep_section(active: list[tuple[dict[str, Any], dict[str, Any]]], rows: list[tuple[datetime, str]],
                 built_on: str, zone) -> list[str]:
    """Checklist of study tasks per session, in session order, counted down to the first day on the page."""
    preps = sorted(((item, s) for item, s in active if item.get("prep")), key=lambda pair: pair[1]["starts_at"])
    if not preps:
        return []
    total = sum(len(item["prep"]) for item, _ in preps)
    done = sum(task["done"] for item, _ in preps for task in item["prep"])
    first = min(start for start, _ in rows).astimezone(zone).date()
    days = (first - date.fromisoformat(built_on[:10])).days
    countdown = f"現地初日の{h(day_label(first.isoformat()))}まで<b>{days}日</b>。" if days > 0 else ""
    body = ['<h2 id="prep">予習</h2>',
            f'<p class="prep-lead">{countdown}{len(preps)}セッションで{total}件、済みは{done}件。</p>', '<ol class="prep">']
    for item, session in preps:
        start = parse_time(session["starts_at"], "starts_at")
        count = sum(task["done"] for task in item["prep"])
        when = f'{day_label(start.astimezone(zone).date().isoformat())} {clock(start, None, zone)}' if start else "時刻未定"
        finished = ' class="all"' if count == len(item["prep"]) else ""
        body.append(f'<li id="prep-{h(session["id"])}"{finished}>'
                    f'<span class="prep-count">{count}/{len(item["prep"])}</span>'
                    f'<span class="prep-when">{h(when)}</span> <span class="id">{h(session["id"])}</span> '
                    f'{h(session.get("title_ja") or session["title"])}<ul class="todo">')
        for task in item["prep"]:
            text = link(task["url"], task["task_ja"]) if task.get("url") else h(task["task_ja"])
            body.append(f'<li class="done">{text}</li>' if task["done"] else f"<li>{text}</li>")
        body.append("</ul></li>")
    body.append("</ol>")
    return body


def refresh_note(refresh: dict[str, Any] | None) -> list[str]:
    """Latest unattended refresh result (scripts/daily_refresh.py); personal page only."""
    if not refresh or not is_text(refresh.get("ran_at")):
        return []
    ran = datetime.fromisoformat(refresh["ran_at"])
    outcome = refresh.get("outcome")
    label = REFRESH_OUTCOMES.get(outcome, "不明")
    flag = ' <span class="badge b-rev">要確認</span>' if outcome in {"error", "skipped"} else ""
    parts = [f'<div class="note"><b>自動調査</b>（毎朝、公式ページとEvents APIを確認）: '
             f'{ran.month}/{ran.day} {ran.strftime("%H:%M")}（日本時間）{h(label)}{flag}']
    if is_text(refresh.get("summary_ja")):
        parts.append(f"<br>{h(refresh['summary_ja'])}")
    changes = [c for c in refresh.get("changes_ja") or [] if is_text(c)]
    if changes:
        parts.append("<ul>" + "".join(f"<li>{h(c)}</li>" for c in changes) + "</ul>")
    if is_text(refresh.get("api_ja")):
        parts.append(f'<br><span class="mut">Events API: {h(refresh["api_ja"])}</span>')
    parts.append("</div>")
    return ["".join(parts)]


URGENT_VERDICT = re.compile(r"adopt-now|urgent|cost|security", re.I)


def whats_new_section(digest: dict[str, Any] | None) -> list[str]:
    """AWS announcements with each project main's verdict (local-data/whats-new/digest.json); personal page only."""
    items = [i for i in (digest or {}).get("items") or [] if is_text(i.get("title"))]
    if not items:
        return []

    def acts(entry: dict[str, Any]) -> bool:
        return any(str(r.get("verdict", "")).startswith(("adopt", "try", "already"))
                   for r in entry.get("reviews") or [])

    def render(entry: dict[str, Any]) -> str:
        title = link(entry["url"], entry["title"]) if is_text(entry.get("url")) else h(entry["title"])
        urgent = any(URGENT_VERDICT.search(str(r.get("verdict", ""))) for r in entry.get("reviews") or [])
        flag = ' <span class="badge b-rev">要確認</span>' if urgent else ""
        lines = "".join(f'<li><b>{h(r.get("project", ""))}</b> {h(r.get("verdict", ""))}: '
                        f'<span class="mut">{h(r.get("reason", ""))}</span></li>'
                        for r in entry.get("reviews") or [])
        trial = (f'<br><b>試したメモ</b>: {h(entry["trial_ja"])}' if is_text(entry.get("trial_ja")) else "")
        return (f'<li>{title}{flag} <span class="mut">{h(entry.get("posted", ""))}</span>'
                f'{trial}<ul>{lines}</ul></li>')

    act = sorted((i for i in items if acts(i)), key=lambda i: i.get("posted", ""), reverse=True)
    rest = sorted((i for i in items if not acts(i)), key=lambda i: i.get("posted", ""), reverse=True)
    updated = digest.get("updated_at") if is_text(digest.get("updated_at")) else ""
    body = ["<h2>最新の発表（What's New）</h2>",
            f'<p class="lead">各プロジェクトのmainが採用を判断。採用・試す{len(act)}件、見送り{len(rest)}件。'
            f'更新は{h(updated[:16].replace("T", " "))}。</p>']
    if act:
        body.append("<ul>" + "".join(render(i) for i in act) + "</ul>")
    if rest:
        body.append(f"<details><summary>見送り（{len(rest)}件）</summary><ul>"
                    + "".join(render(i) for i in rest) + "</ul></details>")
    return body


# Region launches, new instance types and minor versions: folded under each day on the What's New page.
ROUTINE_NEWS = re.compile(r"now (generally )?available in (the )?|expands? (to|availability)|"
                          r"in (additional|more) (AWS )?Regions?|Region expansion|minor version|"
                          r"instances? (are|is) now available|(Announcing|Introducing) .* instances|instance types?", re.I)
VERDICT_JA = (("adopt", "採用"), ("try", "試す"), ("already", "対応済み"), ("skip", "見送り"))
WHATS_NEW_SINCE = "2026-11-17"  # pre:Invent ramp-up


def verdict_ja(verdict: Any) -> str:
    text = str(verdict or "").strip()
    return next((ja for prefix, ja in VERDICT_JA if text.lower().startswith(prefix)), text[:12] or "—")


# What's New product tags whose icon is named differently.
ICON_ALIASES = {
    "amazon-s3": "amazon-simple-storage-service", "amazon-eks": "amazon-elastic-kubernetes-service",
    "amazon-ecr": "amazon-elastic-container-registry", "amazon-msk": "amazon-managed-streaming-for-apache-kafka",
    "amazon-vpc": "amazon-virtual-private-cloud", "amazon-elastic-load-balancing": "elastic-load-balancing",
    "amazon-elasticsearch-service": "amazon-opensearch-service", "amazon-ivs": "amazon-interactive-video-service",
    "amazon-omics": "aws-healthomics", "amazon-quicksuite0": "amazon-quick", "aws-iam": "aws-identity-and-access-management",
    "aws-outposts": "aws-outposts-family", "aws-vpn": "aws-site-to-site-vpn", "aws-health": "aws-health-dashboard",
    "aws-marketplace": "aws-marketplace_light", "cost-usage-reports": "aws-cost-and-usage-report",
}
# What's New marketing categories -> icon key, for items without a product icon.
ICON_CATEGORIES = {
    "analytics": "cat-analytics", "application-services": "cat-application-integration",
    "artificial-intelligence": "cat-artificial-intelligence", "business-productivity": "cat-business-applications",
    "compute": "cat-compute", "contact-center": "cat-customer-experience", "containers": "cat-containers",
    "cost-management": "cat-cloud-financial-management", "databases": "cat-databases",
    "desktop-and-app-streaming": "cat-end-user-computing", "developer-tools": "cat-developer-tools",
    "front-end-web-mobile": "cat-front-end-web-mobile", "game-tech": "cat-games",
    "internet-of-things": "cat-internet-of-things", "management-and-governance": "cat-management-tools",
    "media-services": "cat-media-services", "migration": "cat-migration-modernization",
    "networking": "cat-networking-content-delivery", "networking-and-content-delivery": "cat-networking-content-delivery",
    "quantum-technologies": "cat-quantum-technologies", "security-identity-and-compliance": "cat-security-identity",
    "serverless": "cat-serverless", "storage": "cat-storage",
    "partner-network": "aws-marketplace_light", "aws-marketplace-and-partners": "aws-marketplace_light",
}
PRODUCT_TAG = re.compile(r"#(general-products|aws-aws-products-and-services|aws-product-categories-products)#")


def load_aws_icons(root: Path) -> dict[str, Path]:
    """64px service icons keyed by lower-case name (also a CSS class), and category icons keyed "cat-<name>"."""
    icons = {re.sub(r"[^a-z0-9_-]", "-", f.name[len("Arch_"):-len("_64.svg")].lower()): f
             for f in root.glob("Architecture-Service-Icons_*/*/64/Arch_*_64.svg")}
    icons.update({"cat-" + f.name[len("Arch-Category_"):-len("_64.svg")].lower(): f
                  for f in root.glob("Category-Icons_*/Arch-Category_64/Arch-Category_*_64.svg")})
    return icons


def pick_icon(item: dict[str, Any], icons: dict[str, Path]) -> str | None:
    """Icon of the tagged product named first in the title, else the first tagged product, else a service the
    title names, else the item's category."""
    tags = [t for t in item.get("tags") or [] if is_text(t)]
    title = (item.get("title") or "").lower()

    def named_at(words: str, fallback: int) -> int:
        hit = re.search(rf"\b{re.escape(words)}\b", title)
        return hit.start() if hit else fallback

    found = []
    for order, slug in enumerate(t.rsplit("#", 1)[-1] for t in tags if PRODUCT_TAG.search(t)):
        parts = ICON_ALIASES.get(slug, slug).split("-")
        key = next(("-".join(parts[:n]) for n in range(len(parts), 1, -1) if "-".join(parts[:n]) in icons), None)
        if key:
            found.append((named_at(re.sub(r"^(amazon|aws)-", "", slug).replace("-", " "), len(title) + order), key))
    if not found:
        found = [(at, -len(key), key) for key, path in icons.items()
                 if not key.startswith("cat-") and not key.endswith("_dark")
                 for at in [named_at(icon_label(path).lower(), -1)] if at >= 0]
    if found:
        return min(found)[-1]
    for t in tags:
        if "#marketing-marchitecture#" in t and ICON_CATEGORIES.get(t.rsplit("#", 1)[-1]) in icons:
            return ICON_CATEGORIES[t.rsplit("#", 1)[-1]]
    return None


def icon_label(path: Path) -> str:
    name = re.sub(r"^Arch(-Category)?_|(_Light|_Dark)?_64$", "", path.stem)
    return name.replace("-", " ")


def icon_css(key: str, path: Path) -> str:
    svg = path.read_text(encoding="utf-8")
    svg = re.sub(r"<\?xml[^>]*\?>|<title>.*?</title>|\sid=\"[^\"]*\"", "", svg, flags=re.S)
    svg = re.sub(r">\s+<", "><", svg).strip().replace('"', "'")
    data = quote(svg, safe=" =:/;,.-_'")
    return f'.i-{key}{{background-image:url("data:image/svg+xml,{data}")}}'


def build_whats_new(items: list[dict[str, Any]], digest: dict[str, Any] | None, built_on: str,
                    since: str = WHATS_NEW_SINCE, icons: dict[str, Path] | None = None) -> str:
    """Every AWS What's New item since `since`, by Las Vegas day (newest first), with project verdicts."""
    zone = timezone("America/Los_Angeles", "timezone")
    reviews = {d["url"]: d.get("reviews") or [] for d in (digest or {}).get("items") or [] if is_text(d.get("url"))}

    def chips(url: str, with_reason: bool = False) -> str:
        found = reviews.get(url, [])
        if not found:
            return ""
        out = []
        for r in found:
            ja = verdict_ja(r.get("verdict"))
            css = "badge b-ok" if ja in {"採用", "試す", "対応済み"} else "badge mut"
            out.append(f'<span class="{css}">{h(r.get("project", ""))} {h(ja)}</span>')
        text = " " + " ".join(out)
        if with_reason:
            text += ('<details class="more"><summary>理由</summary><ul>' + "".join(
                f'<li><b>{h(r.get("project", ""))}</b> <span class="mut">{h(r.get("reason", ""))}</span></li>'
                for r in found) + "</ul></details>")
        return text

    rows = []
    for item in items:
        if not (is_text(item.get("title")) and is_text(item.get("posted"))):
            continue
        posted = datetime.fromisoformat(item["posted"].replace("Z", "+00:00")).astimezone(zone)
        if posted.date().isoformat() >= since:
            rows.append((posted, item))
    rows.sort(key=lambda r: r[0], reverse=True)

    used: dict[str, Path] = {}

    def line(when: str, item: dict[str, Any], with_reason: bool = False) -> str:
        title = link(item["url"], item["title"]) if is_text(item.get("url")) else h(item["title"])
        key = pick_icon(item, icons or {})
        if key:
            used[key] = (icons or {})[key]
            label = icon_label(used[key])
            icon = f'<span class="ic i-{h(key)}" role="img" aria-label="{h(label)}"></span>'
            service = "" if key.startswith("cat-") else f' · <span>{h(label)}</span>'
        else:
            icon, service = '<span class="ic" aria-hidden="true"></span>', ""
        return (f'<li>{icon}<div>{title}<div class="wm"><span class="tm">{h(when)}</span>{service}'
                f'{chips(item.get("url", ""), with_reason)}</div></div></li>')

    acts = [(p, i) for p, i in rows if any(verdict_ja(r.get("verdict")) in {"採用", "試す", "対応済み"}
                                          for r in reviews.get(i.get("url", ""), []))]
    days: dict[str, list[tuple[datetime, dict[str, Any]]]] = {}
    for posted, item in rows:
        days.setdefault(posted.date().isoformat(), []).append((posted, item))
    body = [
        "<h1>AWS What's New（re:Invent 2026）</h1>",
        f'<p class="lead">AWSの新機能発表を、ラスベガス時間の日付ごとに新しい順で並べています。'
        f'{h(day_label(since))}以降の{len(rows)}件。最終更新は{h(built_on)}。タイトルを押すと公式ページが開きます。</p>',
        '<p class="mut">関係しそうな発表は各プロジェクトのmainが採用を判断し、その結果を発表の横に付けています。'
        'リージョン追加・新しいインスタンス・マイナーバージョンは日ごとに畳んでいます。</p>',
    ]
    body.append('<nav class="days">' + "".join(
        f'<a href="#d-{h(day)}">{h(day_label(day))}</a>' for day in days) + "</nav>")
    if acts:
        body.append('<h2>プロジェクトで採用・試すもの</h2><ul class="wn">'
                    + "".join(line(day_label(p.date().isoformat()), i, True) for p, i in acts) + "</ul>")
    body.append("<h2>日別</h2>")
    for day, entries in days.items():
        main = [line(p.strftime("%H:%M"), i) for p, i in entries if not ROUTINE_NEWS.search(i["title"])]
        routine = [line(p.strftime("%H:%M"), i) for p, i in entries if ROUTINE_NEWS.search(i["title"])]
        body.append(f'<h3 id="d-{h(day)}">{h(day_label(day))} <span class="mut">{len(entries)}件</span></h3>')
        if main:
            body.append('<ul class="wn">' + "".join(main) + "</ul>")
        if routine:
            body.append(f'<details class="more"><summary>リージョン・インスタンスの追加（{len(routine)}件）</summary>'
                        f'<ul class="wn">' + "".join(routine) + "</ul></details>")
    body.append('<footer>出典は <a href="https://aws.amazon.com/new/" rel="noopener">AWS What\'s New</a>。'
                "タイトルは公式のまま載せています。</footer>")
    meta = '<meta name="summary" content="re:Invent 2026前後のAWS新機能発表の日別一覧と、各プロジェクトの採用判断">\n'
    if used:
        meta += "<style>" + "\n".join(icon_css(k, v) for k, v in sorted(used.items())) + "</style>\n"
    return page("AWS What's New（re:Invent 2026）", meta, "\n".join(body))


def room_line(session: dict[str, Any]) -> str:
    """The official room ("Venue | Level | Room"), without the venue the cell already shows."""
    parts = [part.strip() for part in str(session.get("room") or "").split("|") if part.strip()]
    if parts and parts[0] == session.get("venue"):
        parts = parts[1:]
    return f'<br><span class="room">{h(" · ".join(parts))}</span>' if parts else ""


def build_personal(catalog: dict[str, Any], events: dict[str, Any], schedule: dict[str, Any],
                   shared_url: str | None, created: str, built_on: str, guide: dict[str, Any] | None = None,
                   refresh: dict[str, Any] | None = None, whats_new: dict[str, Any] | None = None) -> str:
    places = place_index(guide)
    report = check_schedule(catalog, schedule, events)
    zone = timezone(schedule["timezone"], "schedule.timezone")
    sessions = {(s["year"], s["id"]): s for s in catalog["sessions"]}
    active = [(item, sessions[(item["year"], item["id"])]) for item in schedule["items"]
              if item["status"] in {"planned", "reserved"}]
    rows: list[tuple[datetime, str]] = []
    for item, session in active:
        start = parse_time(session["starts_at"], "starts_at")
        end = parse_time(session["ends_at"], "ends_at")
        if start is None:
            continue
        status = '<span class="badge b-ok">予約済み</span>' if item["status"] == "reserved" else '<span class="badge">計画</span>'
        if item.get("prep"):
            done = sum(task["done"] for task in item["prep"])
            finished = done == len(item["prep"])
            label = "予習済み" if finished else f"予習 {done}/{len(item['prep'])}"
            status += f' <a class="badge b-prep{" ok" if finished else ""}" href="#prep-{h(session["id"])}">{label}</a>'
        if is_text(item.get("review_ja")):
            status += f' <span class="badge b-rev">見直し中</span><br><span class="mut">{rich(item["review_ja"], places)}</span>'
        title = (f'<span class="id">{h(session["id"])}</span> {link(session["url"], session.get("title_ja") or session["title"])}'
                 f'<br><span class="en">{h(session["title"])} · {h(session["format"])} {h(session["level"])}</span>')
        rows.append((start, f'<tr><td class="tm">{h(clock(start, end, zone))}</td><td>{title}</td>'
                            f'<td>{rich(session["venue"] or "未確認", places)}{room_line(session)}</td><td>{status}</td></tr>'))
    session_list = [s for _, s in active]
    for entry in events["events"]:
        start = parse_time(entry["starts_at"], "starts_at")
        if entry["intent"] not in {"go", "maybe"} or start is None:
            continue
        end = parse_time(entry["ends_at"], "ends_at")
        relation = event_relation(entry, session_list, schedule["transfer_minutes"])
        note = " / ".join(x for x in (entry["note_ja"], relation if relation not in {"なし", "—"} else None) if x)
        rows.append((start, f'<tr><td class="tm">{h(clock(start, end, zone))}</td>'
                            f'<td><span class="badge b-ev">イベント</span> {link(entry["url"], entry["title_ja"] or entry["title"])}'
                            f'<br><span class="mut">{rich(note, places)}</span></td><td>{rich(entry["venue"] or "未確認", places)}</td>'
                            f'<td>{h(EVENT_INTENT[entry["intent"]])}</td></tr>'))
    for plan in (guide or {}).get("plans", []):
        start = parse_time(plan["starts_at"], "starts_at")
        end = parse_time(plan.get("ends_at"), "ends_at")
        title = link(plan["url"], plan["title_ja"]) if is_text(plan.get("url")) else h(plan["title_ja"])
        css, label, state = PLAN_KINDS.get(plan.get("kind"), PLAN_KINDS[None])
        state = "予約済み" if plan.get("booked") is True else state
        badge = f'<span class="badge {css}">{label}</span>'
        rows.append((start, f'<tr><td class="tm">{h(clock(start, end, zone))}</td>'
                            f'<td>{badge} {title}'
                            f'<br><span class="mut">{rich(plan.get("note_ja") or "", places)}</span></td>'
                            f'<td>{rich(plan.get("venue") or "未確認", places)}</td><td>{state}</td></tr>'))
    reviewing = [(item, s) for item, s in active if is_text(item.get("review_ja"))]
    shared = link(shared_url, "共有版の現地ガイド（会場マップ・移動・Tips・全体イベント）") if shared_url else "共有版: 未公開"
    body = [
        "<h1>re:Invent 2026 自分の予定</h1>",
        f'<p class="lead">現地時間（PST）。最終更新は{h(built_on)}。予約{len(active)}件、見直し中{len(reviewing)}件。</p>',
        f'<div class="note">{shared}</div>',
    ]
    body.extend(refresh_note(refresh))
    if report.errors or report.warnings:
        body.append('<div class="note"><b>予定チェック</b><ul>' + "".join(f"<li>{h(m)}</li>" for m in report.errors + report.warnings) + "</ul></div>")
    if reviewing:
        body.append("<h2>見直し中の予約</h2><ul>")
        for item, s in reviewing:
            body.append(f'<li><span class="id">{h(s["id"])}</span> {h(s.get("title_ja") or s["title"])}: {rich(item["review_ja"], places)}</li>')
        body.append("</ul>")
    body.extend(prep_section(active, rows, built_on, zone))
    current = None
    for start, row in sorted(rows, key=lambda r: r[0]):
        day = start.astimezone(zone).date().isoformat()
        if day != current:
            if current is not None:
                body.append("</table></div>")
            body.append(f"<h2>{h(day_label(day))}</h2>")
            body.append('<div class="scroll"><table><tr><th>時間</th><th>内容</th><th>会場</th><th>状態</th></tr>')
            current = day
        body.append(row)
    if current is not None:
        body.append("</table></div>")
    undated = [e for e in events["events"] if e["intent"] in {"go", "maybe"} and e["starts_at"] is None]
    if undated:
        body.append("<h2>時刻未定で気になるイベント</h2><ul>")
        for e in undated:
            body.append(f'<li>{link(e["url"], e["title_ja"] or e["title"])}（{h(day_label(e["date"]) if e["date"] else "日付未定")}）'
                        f' {h(EVENT_INTENT[e["intent"]])}: {rich(e["note_ja"] or "", places)}</li>')
        body.append("</ul>")
    body.extend(whats_new_section(whats_new))
    body.append(f'<footer>カタログ確認日は{h(catalog["checked_on"])}、イベント確認日は{h(events["checked_on"])}。'
                "生成元は data/catalog.json・data/events.json・planning/schedule.json。</footer>")
    meta = (f'<meta name="tags" content="plan, reinvent-2026, aws">\n<meta name="created" content="{h(created)}">\n'
            '<meta name="summary" content="予約セッションと参加予定イベントの日別表。共有版ガイドへのリンク付き">\n')
    return page("re:Invent 2026 自分の予定", meta, "\n".join(body))


def load_config() -> dict[str, Any]:
    return read_json(CONFIG) if CONFIG.exists() else {}


def build(config: dict[str, Any]) -> tuple[Path, Path]:
    catalog = require_valid_catalog(read_json(ROOT / "data" / "catalog.json"))
    events = require_valid_events(read_json(ROOT / "data" / "events.json"))
    schedule = read_json(ROOT / "planning" / "schedule.json")
    guide = merge_guides(read_json(ROOT / "data" / "guide.json"),
                         read_json(PRIVATE_GUIDE) if PRIVATE_GUIDE.exists() else None)
    built_on = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    shared_path = OUT_DIR / "shared" / "index.html"
    personal_path = OUT_DIR / "personal.html"
    shared_path.parent.mkdir(parents=True, exist_ok=True)
    shared_path.write_text(build_shared(events, guide, built_on), encoding="utf-8")
    created = config.get("personal_created") or datetime.now().astimezone().isoformat(timespec="seconds")
    refresh = read_json(REFRESH_STATUS) if REFRESH_STATUS.exists() else None
    whats_new = read_json(WHATS_NEW) if WHATS_NEW.exists() else None
    personal_path.write_text(build_personal(catalog, events, schedule, config.get("shared_url"), created, built_on, guide,
                                            refresh, whats_new), encoding="utf-8")
    if WHATS_NEW_ITEMS.exists():
        items = [json.loads(line) for line in WHATS_NEW_ITEMS.read_text(encoding="utf-8").splitlines() if line.strip()]
        (OUT_DIR / "whats-new.html").write_text(build_whats_new(items, whats_new, built_on, icons=load_aws_icons(AWS_ICONS)),
                                                encoding="utf-8")
    return shared_path, personal_path


def publish(config: dict[str, Any], shared_path: Path, personal_path: Path, shared: bool = True) -> None:
    if shared and config.get("gera_id"):
        subprocess.run(["gera", "update", config["gera_id"], str(shared_path)], check=True)
    elif shared:
        print("共有版は未公開です。初回は gera push で公開し、ID と URL を local-data/site.json に書いてください。")
    for key, source, label in (("personal_path", personal_path, "個人版"),
                               ("whats_new_path", OUT_DIR / "whats-new.html", "What's New")):
        target = config.get(key)
        if not target or not source.exists():
            continue
        # Private gera pages: the artifact manifest hook syncs the copy under ~/html-artifacts.
        target = Path(target).expanduser()
        shutil.copyfile(source, target)
        if MANIFEST_HOOK.exists():
            payload = json.dumps({"tool_input": {"file_path": str(target)}})
            subprocess.run([str(MANIFEST_HOOK)], input=payload, text=True, check=False)
        print(f"{label}を更新: {target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "publish", "publish-personal"))
    args = parser.parse_args(argv)
    try:
        config = load_config()
        shared_path, personal_path = build(config)
        print(f"OK: {shared_path}\nOK: {personal_path}")
        if args.command != "build":
            publish(config, shared_path, personal_path, shared=args.command == "publish")
        return 0
    except (ValidationError, OSError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
