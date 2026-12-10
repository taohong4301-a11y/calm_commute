# -*- coding: utf-8 -*-
"""ODPT (公共交通オープンデータセンター) API v4 client.

Licence audit, done against https://ckan.odpt.org on 2026-12-10:

  Tokyo Metro  - all 10 datasets are 公共交通オープンデータ基本ライセンス
                 (Basic Licence), granted on ordinary developer registration:
                 railway/station info, station timetable, train timetable,
                 train status (delays), passenger survey, GTFS-RT alerts.
  Toei         - all rail datasets are CC BY 4.0, including
                 列車ロケーション情報 (live train locations).
  JR East,
  Keio, Tobu   - realtime feeds are 公共交通オープンデータチャレンジ限定ライセンス
                 (Challenge-only), NOT granted on ordinary registration.

So Tokyo Metro + Toei cover the whole feature set at the lowest permission
tier. Challenge-only operators are excluded unless ODPT_ALLOW_CHALLENGE=1.

The key is passed as the query parameter `acl:consumerKey`, confirmed from a
catalogue resource URL:
  https://api.odpt.org/api/v4/gtfs/realtime/tokyometro_odpt_train_alert?acl:consumerKey=...
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import requests

from . import config

TIER_BASIC = "basic"
TIER_CCBY = "ccby"
TIER_CHALLENGE = "challenge"

OPERATOR_TIER = {
    "odpt.Operator:TokyoMetro": TIER_BASIC,
    "odpt.Operator:Toei": TIER_CCBY,
    "odpt.Operator:JR-East": TIER_CHALLENGE,
    "odpt.Operator:Keio": TIER_CHALLENGE,
    "odpt.Operator:Tobu": TIER_CHALLENGE,
}

# Operators we route on by default: everything available at the lowest tier.
DEFAULT_OPERATORS = ["odpt.Operator:TokyoMetro", "odpt.Operator:Toei"]

GTFS_RT_ALERT_FEEDS = {
    "odpt.Operator:TokyoMetro": "tokyometro_odpt_train_alert",
}


class OdptError(RuntimeError):
    pass


class OdptClient:
    def __init__(self, key: Optional[str] = None, base: Optional[str] = None):
        self.key = (key if key is not None else config.ODPT_KEY) or ""
        self.base = (base or config.ODPT_BASE).rstrip("/")
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "calm-commute-tokyo/0.1"

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    # ------------------------------------------------------------------ cache
    def _cache_path(self, url: str, params: Dict[str, Any]):
        blob = url + "|" + json.dumps(
            {k: v for k, v in params.items() if k != config.ODPT_KEY_PARAM},
            sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]
        return config.CACHE / ("odpt_%s.json" % h)

    def _get(self, datatype: str, params: Optional[Dict[str, Any]] = None,
             ttl: int = None, path: Optional[str] = None) -> List[dict]:
        if not self.enabled:
            raise OdptError("ODPT_KEY is not set")
        ttl = config.TTL_STATIC if ttl is None else ttl
        params = dict(params or {})
        url = "%s/%s" % (self.base, path or datatype)
        cp = self._cache_path(url, params)
        if cp.exists() and (time.time() - cp.stat().st_mtime) < ttl:
            try:
                with open(cp, encoding="utf-8") as f:
                    return json.load(f)
            except (ValueError, OSError):
                pass
        params[config.ODPT_KEY_PARAM] = self.key
        r = self.session.get(url, params=params, timeout=30)
        if r.status_code == 403:
            raise OdptError(
                "403 from ODPT for %s. The key is missing, invalid, or this dataset "
                "needs a higher licence tier than your registration grants "
                "(Challenge-only datasets behave this way)." % datatype)
        if r.status_code == 404:
            raise OdptError("404 from ODPT: no such data class %s" % datatype)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list):
            data = [data]
        try:
            with open(cp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except OSError:
            pass
        return data

    # --------------------------------------------------------------- metadata
    def railways(self, operators: Optional[List[str]] = None) -> List[dict]:
        ops = operators or DEFAULT_OPERATORS
        out: List[dict] = []
        for op in ops:
            out.extend(self._get("odpt:Railway", {"odpt:operator": op}))
        return out

    def stations(self, railway: str) -> List[dict]:
        return self._get("odpt:Station", {"odpt:railway": railway})

    def station_timetable(self, railway: str, station: str,
                          calendar: str = "odpt.Calendar:Weekday") -> List[dict]:
        return self._get("odpt:StationTimetable", {
            "odpt:railway": railway,
            "odpt:station": station,
            "odpt:calendar": calendar,
        })

    def departure_times(self, railway: str, station_odpt: str,
                        after: datetime, before: datetime,
                        weekend: bool = False) -> List[datetime]:
        """Real departure datetimes in [after, before] from odpt:StationTimetable."""
        if not self.enabled or not station_odpt:
            return []
        cal = ("odpt.Calendar:SaturdayHoliday" if weekend
               else "odpt.Calendar:Weekday")
        try:
            rows = self.station_timetable(railway, station_odpt, calendar=cal)
        except OdptError:
            return []
        base_day = after.replace(hour=0, minute=0, second=0, microsecond=0)
        seen = set()
        out: List[datetime] = []
        for row in rows:
            for obj in row.get("odpt:stationTimetableObject") or []:
                hhmm = obj.get("odpt:departureTime")
                if not hhmm or ":" not in hhmm:
                    continue
                try:
                    hh, mm = (int(x) for x in hhmm.split(":", 1))
                except ValueError:
                    continue
                day_offset = 1 if hh >= 24 else 0
                dt = base_day + timedelta(days=day_offset, hours=hh % 24, minutes=mm)
                if after <= dt <= before and dt not in seen:
                    seen.add(dt)
                    out.append(dt)
        out.sort()
        return out

    def train_information(self, operators: Optional[List[str]] = None) -> List[dict]:
        ops = operators or DEFAULT_OPERATORS
        out: List[dict] = []
        for op in ops:
            out.extend(self._get("odpt:TrainInformation", {"odpt:operator": op},
                                 ttl=config.TTL_LIVE))
        return out

    def train_locations(self, railway: str) -> List[dict]:
        """Toei publishes these (CC BY 4.0). Tokyo Metro does not."""
        return self._get("odpt:Train", {"odpt:railway": railway}, ttl=config.TTL_LIVE)

    def passenger_survey(self, operators: Optional[List[str]] = None) -> List[dict]:
        """Station daily passenger counts (Basic licence on Tokyo Metro)."""
        ops = operators or ["odpt.Operator:TokyoMetro"]
        out: List[dict] = []
        for op in ops:
            out.extend(self._get("odpt:PassengerSurvey", {"odpt:operator": op}))
        return out

    # ------------------------------------------------------------ live delays
    def live_delay_risk(self) -> Dict[str, float]:
        """Map railway id -> 0..1 delay risk, from live odpt:TrainInformation.

        ODPT reports a status string per railway; anything other than "normal"
        raises that line's risk, which feeds the w_uncert term and the
        proactive alert.
        """
        out: Dict[str, float] = {}
        try:
            rows = self.train_information()
        except OdptError:
            return out
        for row in rows:
            rid = row.get("odpt:railway")
            if not rid:
                continue
            status = (row.get("odpt:trainInformationStatus") or {})
            if isinstance(status, dict):
                status_txt = " ".join(str(v) for v in status.values())
            else:
                status_txt = str(status or "")
            text = row.get("odpt:trainInformationText") or {}
            if isinstance(text, dict):
                body = " ".join(str(v) for v in text.values())
            else:
                body = str(text or "")
            blob = (status_txt + " " + body)
            risk = 0.08
            for needle, r in (("平常", 0.08), ("normal", 0.08),
                              ("遅延", 0.6), ("delay", 0.6),
                              ("運転見合わせ", 0.95), ("suspend", 0.95),
                              ("直通運転中止", 0.5), ("ダイヤ乱れ", 0.7)):
                if needle in blob.lower() or needle in blob:
                    risk = max(risk, r)
            out[rid] = risk
        return out

    def live_alerts(self) -> List[dict]:
        """Human-readable disruption notes for the alert card."""
        out: List[dict] = []
        try:
            rows = self.train_information()
        except OdptError:
            return out
        for row in rows:
            text = row.get("odpt:trainInformationText") or {}
            if isinstance(text, dict):
                en = text.get("en") or text.get("ja") or ""
                ja = text.get("ja") or ""
            else:
                en = ja = str(text)
            if not en and not ja:
                continue
            if "平常" in ja or "normal" in str(en).lower():
                continue
            out.append({"railway": row.get("odpt:railway"), "en": en, "ja": ja,
                        "time": row.get("dc:date")})
        return out

    # ---------------------------------------------------- network conversion
    def build_network(self, operators: Optional[List[str]] = None) -> dict:
        """Fetch odpt:Railway + odpt:Station and emit the same JSON shape as
        data/network.json, preserving calibrated hop times, car counts, and
        transfer corridor loads from the bundled network where available."""
        ops = operators or DEFAULT_OPERATORS
        lines: Dict[str, dict] = {}
        name_index: Dict[str, List] = {}

        base_lines: Dict[str, dict] = {}
        base_transfers: Dict[tuple, dict] = {}
        try:
            with open(config.DATA / "network.json", encoding="utf-8") as f:
                base_raw = json.load(f)
            base_lines = base_raw.get("lines", {})
            for tr in base_raw.get("transfers", []):
                k1 = (tr["station_en"], tr["from_line"], tr["to_line"])
                k2 = (tr["station_en"], tr["to_line"], tr["from_line"])
                base_transfers[k1] = tr
                base_transfers[k2] = tr
        except (OSError, ValueError):
            pass

        for rw in self.railways(ops):
            rid = rw.get("owl:sameAs") or rw.get("@id")
            if not rid:
                continue
            op = rw.get("odpt:operator", "")
            tier = OPERATOR_TIER.get(op, "unknown")
            if tier == TIER_CHALLENGE and os.environ.get("ODPT_ALLOW_CHALLENGE") != "1":
                continue
            titles = rw.get("odpt:railwayTitle") or {}
            order = rw.get("odpt:stationOrder") or []
            st_titles = {}
            try:
                for st in self.stations(rid):
                    sid = st.get("owl:sameAs") or st.get("@id")
                    t = st.get("odpt:stationTitle") or {}
                    st_titles[sid] = (t.get("en") or st.get("dc:title") or sid.split(".")[-1],
                                      t.get("ja") or st.get("dc:title") or "")
            except OdptError:
                pass

            stations = []
            for item in sorted(order, key=lambda x: x.get("odpt:index", 0)):
                sid = item.get("odpt:station")
                idx = item.get("odpt:index")
                if sid is None or idx is None:
                    continue
                en, ja = st_titles.get(sid, (sid.split(".")[-1], ""))
                stations.append({"index": int(idx),
                                 "code": "%s%02d" % (rw.get("odpt:lineCode") or "?", int(idx)),
                                 "name_en": en, "name_ja": ja, "odpt_station": sid})
            if len(stations) < 2:
                continue
            base_ln = base_lines.get(rid, {})
            line_obj = {
                "id": rid,
                "name_en": titles.get("en") or rw.get("dc:title") or rid.split(".")[-1],
                "name_ja": titles.get("ja") or rw.get("dc:title") or "",
                "code": rw.get("odpt:lineCode") or "",
                "colour": rw.get("odpt:color") or base_ln.get("colour") or "#2F6F6A",
                "cars": base_ln.get("cars", 10),
                "hop_seconds": base_ln.get("hop_seconds", 115),
                "licence": tier,
                "stations": stations,
                "odpt_operator": op,
            }
            if base_ln.get("hop_seconds_list") and len(base_ln["hop_seconds_list"]) == len(stations) - 1:
                line_obj["hop_seconds_list"] = base_ln["hop_seconds_list"]
            if base_ln.get("name_zh"):
                line_obj["name_zh"] = base_ln["name_zh"]
            lines[rid] = line_obj
            for st in stations:
                name_index.setdefault(st["name_en"], []).append((rid, st["index"], st["name_ja"]))

        transfers = []
        for name, lst in name_index.items():
            if len(lst) < 2:
                continue
            for i in range(len(lst)):
                for j in range(i + 1, len(lst)):
                    a, b = lst[i], lst[j]
                    bt = base_transfers.get((name, a[0], b[0]), {})
                    transfers.append({"station_en": name, "station_ja": a[2],
                                      "from_line": a[0], "to_line": b[0],
                                      "minutes": bt.get("minutes", 4),
                                      "corridor_load": bt.get("corridor_load", 0.45),
                                      "note": bt.get("note", "")})

        return {"_meta": {"what": "Built live from ODPT odpt:Railway + odpt:Station",
                          "built": time.strftime("%Y-%m-%d %H:%M:%S"),
                          "lines": len(lines), "transfers": len(transfers),
                          "source": "ODPT API v4"},
                "lines": lines, "transfers": transfers}


_CLIENT: Optional[OdptClient] = None


def get_client() -> OdptClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = OdptClient()
    return _CLIENT
