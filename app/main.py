# -*- coding: utf-8 -*-
"""Calm Commute Tokyo - HTTP API and static host.

Endpoints
    GET  /                 the app
    GET  /api/status       what data is live vs modelled, licence info
    GET  /api/stations     stations the planner knows
    POST /api/plan         {text, profile} or {origin, destination, deadline, profile}
    POST /api/feedback     one-tap after-trip rating; nudges that profile's weights
    GET  /api/alerts       live disruption notes (ODPT), empty without a key
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, delays, odpt
from .congestion import get_model
from .network import Network, get_network
from .nlp import parse as parse_text
from .planner import plan as make_plan
from .sensory import Profile

app = FastAPI(title="Calm Commute Tokyo", version="0.1.0")

_LOCK = threading.Lock()
_FEEDBACK_PATH = config.CACHE / "feedback.jsonl"
_PROFILE_PATH = config.CACHE / "profiles.json"
_LIVE_NET: Optional[Network] = None


# ------------------------------------------------------------------ profiles
def _load_profiles() -> Dict[str, dict]:
    try:
        with open(_PROFILE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_profiles(d: Dict[str, dict]) -> None:
    try:
        with open(_PROFILE_PATH, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def _profile_for(user: Optional[str], supplied: Optional[dict]) -> Profile:
    """Stored profile as the base; anything supplied this request wins."""
    base: Dict[str, Any] = {}
    if user:
        base = dict(_load_profiles().get(user, {}))
    if supplied:
        base.update({k: v for k, v in supplied.items() if v is not None})
    return Profile.from_dict(base)


# -------------------------------------------------------------------- network
def _network() -> Network:
    """Live ODPT network when a key is set, else the bundled graph."""
    global _LIVE_NET
    if not config.live_mode():
        return get_network()
    if _LIVE_NET is not None:
        return _LIVE_NET
    cache = config.CACHE / "network_live.json"
    try:
        if cache.exists() and (datetime.now().timestamp() - cache.stat().st_mtime) < config.TTL_STATIC:
            with open(cache, encoding="utf-8") as f:
                _LIVE_NET = Network(json.load(f))
                return _LIVE_NET
        raw = odpt.get_client().build_network()
        if len(raw.get("lines", {})) >= 2:
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False)
            _LIVE_NET = Network(raw)
            return _LIVE_NET
    except Exception:
        pass
    # live fetch failed: fall back rather than take the app down
    return get_network()


def _live_delays(net) -> Dict[str, float]:
    try:
        risk, _alerts, _p = delays.get_live(net)
        return risk
    except Exception:
        return {}


def _live_alerts(net):
    try:
        _risk, alerts, _p = delays.get_live(net)
        return alerts
    except Exception:
        return []


# ------------------------------------------------------------------ endpoints
@app.get("/api/status")
def status() -> dict:
    net = _network()
    model = get_model()
    return {
        "ok": True,
        "data": config.data_status(),
        "network": {
            "lines": [
                {"id": lid, "name_en": ln["name_en"], "name_ja": ln["name_ja"],
                 "colour": ln.get("colour"), "licence": ln.get("licence", "unknown"),
                 "stations": len(ln["stations"]), "routable": net.line_allowed(lid),
                 "peak_congestion": model.rate_source(lid)}
                for lid, ln in net.lines.items()
            ],
            "stations": sum(len(l["stations"]) for l in net.lines.values()),
            "meta": net.meta,
        },
        "parser": "+".join(config.llm_order() + ["rules"]),
    }


@app.get("/api/stations")
def stations() -> dict:
    return {"ok": True, "stations": _network().known_stations()}


@app.get("/api/alerts")
def alerts() -> dict:
    net = _network()
    risk, items, provider = delays.get_live(net)
    return {"ok": True, "provider": provider,
            "live": provider != "none",
            "description": delays.describe_provider(),
            "alerts": items,
            "affected_lines": {k: round(v, 2) for k, v in sorted(
                risk.items(), key=lambda kv: -kv[1]) if v > 0.1}}


@app.post("/api/plan")
def plan(payload: Dict[str, Any] = Body(...)) -> dict:
    net = _network()
    now = datetime.now()

    text = (payload.get("text") or "").strip()
    parsed: Dict[str, Any] = {}
    if text:
        parsed = parse_text(text, net, now)

    origin = payload.get("origin") or parsed.get("origin")
    destination = payload.get("destination") or parsed.get("destination")

    deadline_raw = payload.get("deadline") or parsed.get("deadline")
    deadline: Optional[datetime] = None
    if deadline_raw:
        try:
            deadline = datetime.fromisoformat(str(deadline_raw))
        except ValueError:
            from .nlp import parse_time
            deadline = parse_time(str(deadline_raw), now)

    if not destination:
        return JSONResponse(status_code=400, content={
            "ok": False, "error": "no_destination",
            "message": "Tell me where you need to get to, for example "
                       "\"Otemachi by 10:00\".",
            "parsed": parsed})
    if not deadline:
        # no stated deadline: plan for arriving within the next two hours
        deadline = (now + timedelta(hours=2)).replace(second=0, microsecond=0)

    supplied = dict(payload.get("profile") or {})
    for k, v in (parsed.get("sensitivities") or {}).items():
        supplied.setdefault(k, v)
    if parsed.get("language"):
        supplied.setdefault("language", parsed["language"])
    profile = _profile_for(payload.get("user"), supplied)

    errands = payload.get("errands")
    if errands is None:
        errands = parsed.get("errands") or []

    result = make_plan(origin=origin or "Shinjuku", dest=destination,
                       deadline=deadline, profile=profile, errands=errands,
                       live_delays=_live_delays(net), net=net, model=get_model())
    result["parsed"] = parsed
    result["profile_used"] = {
        "noise": profile.noise, "crowd": profile.crowd,
        "seat_need": profile.seat_need, "unpredictability": profile.unpredictability,
        "lambda_minutes": profile.lambda_minutes, "language": profile.language,
    }
    result["alerts"] = _live_alerts(net)[:3]
    if not result.get("ok"):
        return JSONResponse(status_code=200, content=result)
    return result


@app.post("/api/feedback")
def feedback(payload: Dict[str, Any] = Body(...)) -> dict:
    """One-tap rating after a trip. 'too_loud', 'too_crowded', 'no_seat',
    'fine', 'too_slow' - each nudges that person's weights a little."""
    user = (payload.get("user") or "").strip()
    verdict = (payload.get("verdict") or "").strip()
    if not user:
        raise HTTPException(status_code=400, detail="user is required")
    allowed = {"too_loud", "too_crowded", "no_seat", "delays_hurt", "fine", "too_slow"}
    if verdict not in allowed:
        raise HTTPException(status_code=400,
                            detail="verdict must be one of %s" % sorted(allowed))

    step = 0.08
    with _LOCK:
        profiles = _load_profiles()
        p = profiles.get(user) or {}
        cur = Profile.from_dict(p)
        noise, crowd = cur.noise, cur.crowd
        seat, unc = cur.seat_need, cur.unpredictability
        lam = cur.lambda_minutes

        if verdict == "too_loud":
            noise = min(1.0, noise + step)
            lam = min(180.0, lam + 5)
        elif verdict == "too_crowded":
            crowd = min(1.0, crowd + step)
            lam = min(180.0, lam + 5)
        elif verdict == "no_seat":
            seat = min(1.0, seat + step)
        elif verdict == "delays_hurt":
            unc = min(1.0, unc + step)
        elif verdict == "too_slow":
            lam = max(0.0, lam - 8)
        elif verdict == "fine":
            # it worked: relax very slightly so the model does not drift upward
            noise = max(0.0, noise - step / 3)
            crowd = max(0.0, crowd - step / 3)

        profiles[user] = {"noise": round(noise, 3), "crowd": round(crowd, 3),
                          "seat_need": round(seat, 3),
                          "unpredictability": round(unc, 3),
                          "lambda_minutes": round(lam, 1),
                          "language": cur.language,
                          "updated": datetime.now().isoformat()}
        _save_profiles(profiles)

        try:
            with open(_FEEDBACK_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps({"user": user, "verdict": verdict,
                                    "option": payload.get("option"),
                                    "at": datetime.now().isoformat()},
                                   ensure_ascii=False) + "\n")
        except OSError:
            pass

    return {"ok": True, "profile": profiles[user],
            "message": "Thanks. I'll weight your next plan accordingly."}


@app.get("/api/profile/{user}")
def get_profile(user: str) -> dict:
    return {"ok": True, "profile": _load_profiles().get(user)}


# --------------------------------------------------------------- static files
if config.WEB.exists():
    app.mount("/static", StaticFiles(directory=str(config.WEB)), name="static")


@app.get("/")
def index():
    f = config.WEB / "index.html"
    if not f.exists():
        return JSONResponse({"ok": True, "message": "API is up; no web/index.html yet."})
    return FileResponse(str(f))


@app.get("/healthz")
def healthz():
    return {"ok": True, "live_odpt": config.live_mode()}
