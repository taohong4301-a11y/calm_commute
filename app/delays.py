# -*- coding: utf-8 -*-
"""Live disruption layer: where delay information comes from, and what it does.

Providers
---------
odpt      Licensed, first-party, needs ODPT_KEY. The default once a key exists.
yahoo     Scrapes the public 運行情報 summary page. OFF BY DEFAULT: opt in with
          DELAY_PROVIDER=yahoo. Intended for your own use, not for
          redistributing to other people from a public deployment.
none      No live data; the planner falls back to per-line baseline risk.

Why no operator sites: Tokyo Metro's own 運行情報 page answers automated
requests with HTTP 403, i.e. it refuses bots, so we do not touch it. Toei's
page is JavaScript-rendered and returns nothing useful to a plain fetch.

What a delay actually does
--------------------------
A disruption is NOT a single multiplier on one line. It does three separate
things, which this module models separately:

  1. On the affected line, trains bunch: the one after the gap is far more
     crowded than the one before. We raise that line's risk term.
  2. Passengers DIVERT onto parallel lines, which show no delay of their own.
     This is often the larger effect and it is what a per-line multiplier can
     never express. We spread a fraction of the disruption onto lines that
     share stations with the affected one.
  3. The effect DECAYS once service recovers.

All of it is still an estimate, and the UI says so.
"""
from __future__ import annotations

import re
import time
import unicodedata
from typing import Dict, List, Optional, Tuple

from . import config

# Status text -> risk, 0..1. Checked longest-first so 運転見合わせ wins over 運転.
STATUS_RISK = [
    ("運転見合わせ", 0.95),
    ("運転を見合わせ", 0.95),
    ("直通運転中止", 0.55),
    ("ダイヤ乱れ", 0.70),
    ("列車遅延", 0.60),
    ("遅延", 0.60),
    ("運転状況", 0.35),
    ("一部運休", 0.50),
    ("平常運転", 0.08),
]
NORMAL_RISK = 0.08

# Fraction of a disruption that lands on connected lines as diverted crowds.
DIVERSION_SHARE = 0.35
# A line only counts as an alternative if it shares at least this many stations.
DIVERSION_MIN_SHARED = 2

_CACHE: Dict[str, Tuple[float, object]] = {}


def _cached(key: str, ttl: int):
    hit = _CACHE.get(key)
    if hit and (time.time() - hit[0]) < ttl:
        return hit[1]
    return None


def _store(key: str, value):
    _CACHE[key] = (time.time(), value)
    return value


def _norm_ja(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"\s+", "", s)


def status_to_risk(text: str) -> float:
    t = _norm_ja(text)
    for needle, risk in STATUS_RISK:
        if needle in t:
            return risk
    return NORMAL_RISK


# --------------------------------------------------------------------- ODPT
def _odpt_delays() -> Tuple[Dict[str, float], List[dict]]:
    from . import odpt
    client = odpt.get_client()
    if not client.enabled:
        return {}, []
    try:
        return client.live_delay_risk(), client.live_alerts()
    except Exception:
        return {}, []


# -------------------------------------------------------------------- Yahoo
YAHOO_URL = "https://transit.yahoo.co.jp/diainfo/area/4"   # 関東
_ROW = re.compile(
    r"<tr[^>]*>\s*<td[^>]*>\s*<a[^>]*>([^<]{2,40})</a>\s*</td>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>",
    re.S)


def _strip(h: str) -> str:
    return _norm_ja(re.sub(r"<[^>]+>", "", h or ""))


def _yahoo_rows() -> List[Tuple[str, str, str]]:
    """(line_name_ja, status, detail). Cached; never raises."""
    cached = _cached("yahoo", max(60, config.TTL_LIVE))
    if cached is not None:
        return cached
    try:
        import requests
        r = requests.get(
            YAHOO_URL, timeout=20,
            headers={"User-Agent": "calm-commute/0.1 (personal transit assistant)",
                     "Accept-Language": "ja"})
        if r.status_code != 200:
            return _store("yahoo", [])
        r.encoding = r.apparent_encoding or "utf-8"
        out = []
        for name, status, detail in _ROW.findall(r.text):
            out.append((_norm_ja(name), _strip(status), _strip(detail)))
        return _store("yahoo", out)
    except Exception:
        return _store("yahoo", [])


def _line_name_index(net) -> Dict[str, str]:
    """Japanese line name -> railway id, with and without operator prefixes."""
    idx = {}
    for lid, ln in net.lines.items():
        ja = _norm_ja(ln.get("name_ja") or "")
        if not ja:
            continue
        idx[ja] = lid
        if lid.startswith("odpt.Railway:TokyoMetro."):
            idx["東京メトロ" + ja] = lid
            idx["メトロ" + ja] = lid
        elif lid.startswith("odpt.Railway:Toei."):
            idx["都営" + ja] = lid
            idx["都営地下鉄" + ja] = lid
            if not ja.startswith("都営"):
                idx["都営" + ja.replace("線", "") + "線"] = lid
    return idx


def _yahoo_delays(net) -> Tuple[Dict[str, float], List[dict]]:
    rows = _yahoo_rows()
    if not rows:
        return {}, []
    idx = _line_name_index(net)
    risk: Dict[str, float] = {}
    alerts: List[dict] = []
    seen_alert = set()
    for name, status, detail in rows:
        lid = idx.get(name)
        if not lid:
            # tolerate "東京メトロ丸ノ内線(方南町支線)" style suffixes
            for k, v in idx.items():
                if name.startswith(k):
                    lid = v
                    break
        if not lid:
            continue
        r = status_to_risk(status)
        risk[lid] = max(risk.get(lid, 0.0), r)
        # the page lists troubled lines once in a summary block and again in
        # the full table, so the same incident arrives twice
        key = (lid, status)
        if r > NORMAL_RISK and key not in seen_alert:
            seen_alert.add(key)
            alerts.append({"railway": lid, "ja": "%s：%s %s" % (name, status, detail),
                           "en": "%s: %s" % (name, status), "source": "Yahoo 運行情報"})
    return risk, alerts


# ---------------------------------------------------------------- diversion
def apply_diversion(risk: Dict[str, float], net) -> Dict[str, float]:
    """Spread part of each disruption onto the lines people switch to.

    A line that shares stations with a disrupted line absorbs its passengers,
    so it gets more crowded without any delay of its own. Without this, the
    model only ever flags the broken line and tells people to take the
    alternative that is about to fill up.
    """
    if not risk:
        return risk
    out = dict(risk)
    # station name sets per line, for overlap counting
    names: Dict[str, set] = {}
    for lid, ln in net.lines.items():
        names[lid] = {s["name_en"] for s in ln["stations"]}

    for lid, r in risk.items():
        excess = r - NORMAL_RISK
        if excess <= 0.1 or lid not in names:
            continue
        for other, other_names in names.items():
            if other == lid:
                continue
            shared = len(names[lid] & other_names)
            if shared < DIVERSION_MIN_SHARED:
                continue
            # more shared stations -> more of the flow it can absorb
            weight = min(1.0, shared / 5.0)
            bump = excess * DIVERSION_SHARE * weight
            out[other] = min(1.0, max(out.get(other, NORMAL_RISK), NORMAL_RISK) + bump)
    return out


# ------------------------------------------------------------------ public
def provider_name() -> str:
    p = (config.DELAY_PROVIDER or "auto").lower()
    if p == "auto":
        return "odpt" if config.live_mode() else "none"
    return p


def get_live(net) -> Tuple[Dict[str, float], List[dict], str]:
    """(risk by railway id, alerts, provider actually used)."""
    p = provider_name()
    if p == "odpt":
        risk, alerts = _odpt_delays()
    elif p == "yahoo":
        risk, alerts = _yahoo_delays(net)
    else:
        return {}, [], "none"
    if not risk:
        return {}, alerts, p
    return apply_diversion(risk, net), alerts, p


def describe_provider() -> str:
    p = provider_name()
    return {
        "odpt": "ODPT train information (licensed, live)",
        "yahoo": "Yahoo 運行情報 summary page (scraped; opt-in, for personal use)",
        "none": "per-line baseline estimate (no live feed configured)",
    }.get(p, p)
