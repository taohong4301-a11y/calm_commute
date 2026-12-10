# -*- coding: utf-8 -*-
"""Turns a request into three options, a load-by-departure chart and a timeline.

Search: for every structurally distinct route, try every plausible departure in
the window, score each, drop anything that misses the deadline, then take
calmest / balanced / fastest off the Pareto front.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from . import config
from .congestion import CongestionModel, get_model, load_band
from .i18n import t as T
from .network import Itinerary, Network, get_network
from .sensory import Profile, Scored, choose_options, choose_three, score

# How far before the deadline we are willing to look for a calmer departure.
SEARCH_BACK_MINUTES = 105
# Door-to-station and station-to-door defaults (no walking-router in the demo).
WALK_TO_STATION_MIN = 13
WALK_FROM_STATION_MIN = 6
# Buffer so a plan does not have you sprinting from the platform.
ARRIVE_BUFFER_MIN = 5
# Tokyo subways run roughly 05:00 to 00:30. Without this the planner will
# cheerfully offer you a 03:00 departure.
SERVICE_FIRST_HOUR = 5
SERVICE_LAST_HOUR = 0
SERVICE_LAST_MINUTE = 30


def in_service(t: datetime) -> bool:
    if t.hour >= SERVICE_FIRST_HOUR:
        return True
    return t.hour == SERVICE_LAST_HOUR and t.minute <= SERVICE_LAST_MINUTE


def _venues() -> List[dict]:
    try:
        with open(config.DATA / "venues.json", encoding="utf-8") as f:
            return json.load(f).get("venues", [])
    except (OSError, ValueError):
        return []


def candidate_departures(deadline: datetime, longest_seconds: int,
                         model: CongestionModel, weekend: bool) -> List[datetime]:
    """Departure grid: modelled headways now, real timetables once ODPT is on."""
    latest = deadline - timedelta(seconds=longest_seconds) - timedelta(minutes=ARRIVE_BUFFER_MIN)
    earliest = latest - timedelta(minutes=SEARCH_BACK_MINUTES)
    out, t = [], earliest.replace(second=0, microsecond=0)
    # align to a clean minute grid
    t -= timedelta(minutes=t.minute % 5)
    while t <= latest:
        if in_service(t):
            out.append(t)
        t += timedelta(minutes=model.headway_minutes(t, weekend))
    return out


def plan(origin: str, dest: str, deadline: datetime, profile: Profile,
         errands: Optional[List[str]] = None,
         weekend: Optional[bool] = None,
         live_delays: Optional[Dict[str, float]] = None,
         net: Optional[Network] = None,
         model: Optional[CongestionModel] = None,
         constraints: Optional[Dict] = None) -> dict:
    net = net or get_network()
    model = model or get_model()
    if weekend is None:
        weekend = deadline.weekday() >= 5

    from .i18n import norm_lang
    lang = norm_lang(profile.language)

    constraints = dict(constraints or {})
    routes = net.routes(origin, dest, max_routes=6)

    relaxed: List[str] = []
    if routes and constraints.get("max_transfers") is not None:
        cap = int(constraints["max_transfers"])
        kept = [r for r in routes if r.n_transfers <= cap]
        if kept:
            routes = kept
        else:
            # asking for something that does not exist is not a failure; say so
            relaxed.append("max_transfers")

    if routes and constraints.get("exclude_signature"):
        want_out = tuple(constraints["exclude_signature"])
        kept = [r for r in routes if r.line_signature != want_out]
        if kept:
            routes = kept

    if not routes:
        o_en, o_ja = net.display_name(origin)
        d_en, d_ja = net.display_name(dest)
        a = o_ja if (lang == "ja" and o_ja) else o_en
        b = d_ja if (lang == "ja" and d_ja) else d_en
        return {"ok": False,
                "error": "no_route",
                "message": T(lang, "err.no_route", a=a, b=b),
                "origin": origin, "destination": dest}

    longest = max(r.total_seconds for r in routes)
    departures = candidate_departures(deadline, longest, model, weekend)

    not_before = constraints.get("depart_not_before")
    not_after = constraints.get("depart_not_after")
    if isinstance(not_before, str):
        try:
            not_before = datetime.fromisoformat(not_before)
        except ValueError:
            not_before = None
    if isinstance(not_after, str):
        try:
            not_after = datetime.fromisoformat(not_after)
        except ValueError:
            not_after = None

    if not_before or not_after:
        window = [d for d in departures
                  if (not not_before or d >= not_before)
                  and (not not_after or d <= not_after)]
        if window:
            departures = window
        else:
            # the shift pushed past what is possible; keep the plan, note it
            relaxed.append("depart_shift")

    scored: List[Scored] = []
    live_client = None
    if config.live_mode():
        from . import odpt
        live_client = odpt.get_client()

    for it in routes:
        route_deps = departures
        if live_client and it.legs and departures:
            first_leg = it.legs[0]
            st_meta = net._by_line_index.get((first_leg.line_id, first_leg.from_index), {})
            odpt_st = st_meta.get("odpt_station")
            if odpt_st:
                live_deps = live_client.departure_times(
                    first_leg.line_id, odpt_st,
                    departures[0], departures[-1], weekend=weekend)
                if live_deps:
                    route_deps = live_deps
        for dep in route_deps:
            s = score(it, dep, profile, model, weekend, live_delays, deadline=deadline)
            if s.arrive <= deadline - timedelta(minutes=ARRIVE_BUFFER_MIN):
                scored.append(s)

    if not scored:
        if not departures:
            return {"ok": False, "error": "outside_service_hours",
                    "message": T(lang, "err.no_service", time=_hhmm(deadline)),
                    "origin": origin, "destination": dest}
        return {"ok": False, "error": "deadline_too_tight",
                "message": T(lang, "err.tight", time=_hhmm(deadline),
                             min=int(round(min(r.total_seconds for r in routes) / 60.0))),
                "origin": origin, "destination": dest}

    picks = choose_three(scored, profile.lambda_minutes)
    options = choose_options(scored, max_n=3, lambda_minutes=profile.lambda_minutes)
    chart = load_chart(scored)
    chosen = options[0][1] if options else None
    no_tradeoff = (picks["calmest"] is not None and picks["fastest"] is not None
                   and picks["calmest"] is picks["fastest"])

    out = {
        "ok": True,
        "origin": dict(zip(("en", "ja"), net.display_name(origin))),
        "destination": dict(zip(("en", "ja"), net.display_name(dest))),
        "deadline": deadline.isoformat(),
        "weekend": weekend,
        "profile": profile.as_chips(),
        "options": [],
        "chart": chart,
        "timeline": timeline(chosen, net, errands or [], lang),
        "alerts": [],
        "data_status": config.data_status(),
        "candidates_considered": len(scored),
        "routes_considered": len(routes),
        "no_tradeoff": no_tradeoff,
        "language": lang,
        "constraints_applied": {k: v for k, v in constraints.items() if v is not None},
        "constraints_relaxed": relaxed,
    }

    for key, s in options:
        out["options"].append(describe(s, T(lang, "tag." + key), key, picks, lang))

    if no_tradeoff:
        out["lead"] = T(lang, "lead.no_tradeoff")
    return out


def _line_name(leg, lang: str) -> str:
    if lang in ("ja", "zh") and leg.line_name_ja:
        return leg.line_name_ja
    return leg.line_name_en


def _st_name(leg, which: str, lang: str) -> str:
    if lang in ("ja", "zh"):
        v = leg.from_ja if which == "from" else leg.to_ja
        if v:
            return v
    return leg.from_en if which == "from" else leg.to_en


def describe(s: Scored, tag: str, key: str,
             picks: Dict[str, Optional[Scored]], lang: str = "en") -> dict:
    it = s.itinerary
    first = s.legs[0]
    lines = " → ".join(_line_name(l.leg, lang) for l in s.legs)
    seat_pct = int(round(first.seat_chance * 100))

    if len(s.legs) > 1:
        detail_bits = [lines]
    else:
        detail_bits = [T(lang, "detail.from", line=_line_name(first.leg, lang),
                         station=_st_name(first.leg, "from", lang))]
    detail_bits.append(T(lang, "detail.car", car=first.car))
    detail_bits.append(T(lang, "detail.seat", pct=seat_pct))
    if it.n_transfers == 0:
        detail_bits.append(T(lang, "detail.no_transfers"))
    else:
        kk = "detail.transfers.plural" if it.n_transfers > 1 else "detail.transfers"
        detail_bits.append(T(lang, kk, n=it.n_transfers))

    calm, fast = picks.get("calmest"), picks.get("fastest")
    note = _note(s, key, calm, fast, lang)

    return {
        "key": key,
        "tag": tag,
        "depart": _hhmm(s.depart),
        "arrive": _hhmm(s.arrive),
        "depart_iso": s.depart.isoformat(),
        "arrive_iso": s.arrive.isoformat(),
        "minutes": s.minutes,
        "load": round(s.load, 3),
        "load_band": s.band,
        "load_label": {"low": "Low", "medium": "Medium", "high": "High"}[s.band],
        "detail": " · ".join(detail_bits),
        "note": note,
        "car": first.car,
        "cars": first.leg.cars,
        "seat_chance": round(first.seat_chance, 3),
        "transfers": it.n_transfers,
        "components": s.components,
        "legs": [
            {
                "line_id": l.leg.line_id,
                "line": l.leg.line_name_en,
                "line_ja": l.leg.line_name_ja,
                "colour": l.leg.line_colour,
                "from": l.leg.from_en, "from_ja": l.leg.from_ja,
                "to": l.leg.to_en, "to_ja": l.leg.to_ja,
                "stops": l.leg.stops,
                "minutes": int(round(l.leg.seconds / 60.0)),
                "toward_cbd": round(l.leg.toward_cbd, 3),
                "car": l.car, "cars": l.leg.cars,
                "crowding": round(l.crowding, 3),
                "seat_chance": round(l.seat_chance, 3),
                "noise": round(l.noise, 3),
                "delay_risk": round(l.delay_risk, 3),
            } for l in s.legs
        ],
        "transfer_notes": [
            {"station": t.station_en, "station_ja": t.station_ja,
             "minutes": t.minutes, "note": t.note} for t in it.transfers
        ],
    }


def _hhmm(dt: datetime) -> str:
    """8:40 rather than 08:40, portably (Windows has no %-H)."""
    return "%d:%02d" % (dt.hour, dt.minute)


def _note(s: Scored, key: str, calm: Optional[Scored], fast: Optional[Scored],
          lang: str = "en") -> str:
    """The trade-off, in plain language and only when it is real."""
    lines = " → ".join(_line_name(l.leg, lang) for l in s.legs)

    if key == "calmest":
        if fast is not None and fast is not s:
            dmin = int(round((fast.depart - s.depart).total_seconds() / 60.0))
            if dmin > 0 and fast.load > 0.02:
                ratio = s.load / fast.load
                if ratio <= 0.9:
                    return T(lang, "note.calmest.big", min=dmin,
                             pct=int(round(ratio * 100)))
                return T(lang, "note.calmest.small", min=dmin)
        return T(lang, "note.calmest.plain")

    if key == "fastest":
        if calm is not None and calm is not s and calm.load > 0.02:
            extra = int(round((s.load - calm.load) * 100))
            if extra >= 4:
                return T(lang, "note.fastest.cost", pts=extra)
        return T(lang, "note.fastest.plain")

    if key == "balanced":
        return T(lang, "note.balanced")

    if key == "alt_route":
        bits = [T(lang, "note.alt_route", lines=lines)]
        if s.itinerary.n_transfers == 0:
            bits.append(T(lang, "note.alt_route.direct"))
        if calm is not None:
            bits.append(T(lang, "note.alt_route.worse" if s.load > calm.load + 0.03
                          else "note.alt_route.similar"))
        return " ".join(bits)

    if key == "alt_time":
        return T(lang, "note.alt_time")

    return ""


def load_chart(scored: List[Scored], slot_minutes: int = 5) -> dict:
    """For each departure slot, the calmest achievable load. This is the
    'sensory load by departure time' chart from the mockup."""
    best: Dict[datetime, Scored] = {}
    for s in scored:
        slot = s.depart.replace(second=0, microsecond=0)
        slot -= timedelta(minutes=slot.minute % slot_minutes)
        cur = best.get(slot)
        if cur is None or s.load < cur.load:
            best[slot] = s
    slots = sorted(best.keys())
    bars = []
    for t in slots:
        s = best[t]
        bars.append({
            "time": _hhmm(t),
            "time_iso": t.isoformat(),
            "load": round(s.load, 3),
            "percent": int(round(s.load * 100)),
            "band": load_band(s.load),
            "arrive": _hhmm(s.arrive),
            "minutes": s.minutes,
        })
    calm_idx = min(range(len(bars)), key=lambda i: bars[i]["load"]) if bars else -1
    return {"bars": bars, "calmest_index": calm_idx, "slot_minutes": slot_minutes}


def timeline(s: Optional[Scored], net: Network, errands: List[str],
             lang: str = "en") -> List[dict]:
    """Door to destination, as in the mockup's second screen."""
    if s is None:
        return []
    out: List[dict] = []
    out.append({"time": _hhmm(s.depart - timedelta(minutes=WALK_TO_STATION_MIN)),
                "title": T(lang, "tl.leave_home"),
                "note": T(lang, "tl.leave_home.note", min=WALK_TO_STATION_MIN)})

    first = s.legs[0]
    out.append({"time": _hhmm(s.depart - timedelta(minutes=2)),
                "title": T(lang, "tl.station", station=_st_name(first.leg, "from", lang)),
                "note": T(lang, "tl.station.note")})

    t = s.depart
    for i, l in enumerate(s.legs):
        out.append({
            "time": _hhmm(t),
            "title": T(lang, "tl.ride", line=_line_name(l.leg, lang), car=l.car),
            "note": T(lang, "tl.ride.note",
                      a=_st_name(l.leg, "from", lang), b=_st_name(l.leg, "to", lang),
                      stops=l.leg.stops,
                      stopword=T(lang, "stop" if l.leg.stops == 1 else "stops"),
                      min=int(round(l.leg.seconds / 60.0)),
                      seat=int(round(l.seat_chance * 100)),
                      band=T(lang, "band." + load_band(l.crowding))),
        })
        t = t + timedelta(seconds=l.leg.seconds)
        if i < len(s.itinerary.transfers):
            tr = s.itinerary.transfers[i]
            st = tr.station_ja if (lang in ("ja", "zh") and tr.station_ja) else tr.station_en
            note = T(lang, "tl.change.note", station=st, min=tr.minutes)
            if tr.note and lang == "en":
                note += " " + tr.note
            out.append({"time": _hhmm(t),
                        "title": T(lang, "tl.change", station=st), "note": note})
            t = t + timedelta(seconds=tr.minutes * 60 + 60)

    out.append({"time": _hhmm(s.arrive),
                "title": T(lang, "tl.arrive", station=_st_name(s.legs[-1].leg, "to", lang)),
                "note": T(lang, "tl.arrive.note")})

    for name in errands:
        v = _match_venue(name)
        if v:
            hour, busy = _quietest_hour(v, after=s.arrive.hour)
            out.append({"time": "%d:00" % hour, "title": v["name"],
                        "note": T(lang, "tl.errand.note", busy=busy,
                                  extra=(v.get("note", "") if lang == "en" else ""))})
        else:
            out.append({"time": "", "title": name.title(),
                        "note": T(lang, "tl.errand.unknown")})
    return out


def _match_venue(name: str) -> Optional[dict]:
    n = (name or "").strip().lower()
    if not n:
        return None
    for v in _venues():
        if n in v["name"].lower() or n in (v.get("kind", "").lower()):
            return v
    return None


def _quietest_hour(v: dict, after: int = 0):
    hourly = v.get("hourly_busyness", {})
    items = [(int(h), int(b)) for h, b in hourly.items() if int(h) >= after]
    if not items:
        items = [(int(h), int(b)) for h, b in hourly.items()]
    if not items:
        return (after or 14), 50
    h, b = min(items, key=lambda x: x[1])
    return h, b
