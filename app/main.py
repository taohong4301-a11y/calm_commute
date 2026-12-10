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

from fastapi import Body, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, delays, odpt
from .congestion import get_model
from .network import Network, get_network
from . import conversation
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


@app.get("/api/selftest")
def selftest() -> dict:
    """Is the language model actually reachable, or are we silently on rules?

    Parsing falls back to rules by design, which means a bad key or a wrong
    model name is invisible. This calls each configured provider for real and
    reports the provider's own error message. It never returns the key.
    """
    from .nlp import probe
    result = probe()
    result["note"] = ("The app works fully on rules alone; a failure here only "
                      "means free-text parsing is less flexible.")
    return result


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
    ctx = payload.get("context") if isinstance(payload.get("context"), dict) else None

    parsed: Dict[str, Any] = {}
    if text:
        # Interpret in the light of the plan already on screen: "晚一点" only
        # means something relative to the last answer.
        parsed = conversation.interpret(text, ctx, net, now)

    origin = payload.get("origin") or parsed.get("origin")
    destination = payload.get("destination") or parsed.get("destination")
    if parsed.get("mode") == "refine" and ctx:
        origin = origin or ctx.get("origin")
        destination = destination or ctx.get("destination")

    deadline_raw = payload.get("deadline") or parsed.get("deadline")
    if not deadline_raw and parsed.get("mode") == "refine" and ctx:
        deadline_raw = ctx.get("deadline")
    deadline: Optional[datetime] = None
    if deadline_raw:
        try:
            deadline = datetime.fromisoformat(str(deadline_raw))
        except ValueError:
            from .nlp import parse_time
            deadline = parse_time(str(deadline_raw), now)

    # A conversation is already under way: if we could not pick a destination
    # out of this message, carry the previous trip forward rather than
    # answering an error. Re-planning the same trip is always better than
    # telling someone who is mid-conversation that we understood nothing.
    if not destination and ctx and ctx.get("destination"):
        destination = ctx.get("destination")
        origin = origin or ctx.get("origin")
        parsed["mode"] = parsed.get("mode") or "new"
        parsed["carried_over"] = True

    if not destination:
        from .i18n import norm_lang, t as T
        lang0 = norm_lang((payload.get("profile") or {}).get("language")
                          or parsed.get("language") or "en")
        return JSONResponse(status_code=400, content={
            "ok": False, "error": "no_destination",
            "message": T(lang0, "err.no_destination"),
            "parsed": parsed})
    if not deadline:
        # no stated deadline: plan for arriving within the next two hours
        deadline = (now + timedelta(hours=2)).replace(second=0, microsecond=0)

    supplied = dict(payload.get("profile") or {})

    # Carry the conversation's own adjustments forward. Saying "太吵了" raises
    # the noise weight and the time budget; the next message must not quietly
    # reset them back to the sliders.
    if parsed.get("mode") == "refine" and ctx:
        for k, v in (ctx.get("sensitivities") or {}).items():
            if isinstance(v, (int, float)):
                supplied[k] = v
        if isinstance(ctx.get("lambda_minutes"), (int, float)):
            supplied["lambda_minutes"] = ctx["lambda_minutes"]

    # A refinement's sensitivities are deliberate, so they override the
    # sliders rather than only filling gaps.
    for k, v in (parsed.get("sensitivities") or {}).items():
        if parsed.get("mode") == "refine":
            supplied[k] = v
        else:
            supplied.setdefault(k, v)
    if parsed.get("language"):
        supplied.setdefault("language", parsed["language"])

    delta = parsed.get("profile_delta") or {}
    if isinstance(delta.get("lambda_minutes"), (int, float)):
        base_lambda = supplied.get("lambda_minutes")
        if base_lambda is None:
            base_lambda = _profile_for(payload.get("user"), None).lambda_minutes
        supplied["lambda_minutes"] = max(0.0, min(180.0,
                                                  float(base_lambda) + float(delta["lambda_minutes"])))
    profile = _profile_for(payload.get("user"), supplied)

    errands = payload.get("errands")
    if errands is None:
        errands = parsed.get("errands") or []
        if not errands and parsed.get("mode") == "refine" and ctx:
            errands = ctx.get("errands") or []

    constraints = _build_constraints(parsed, ctx)

    result = make_plan(origin=origin or "Shinjuku", dest=destination,
                       deadline=deadline, profile=profile, errands=errands,
                       live_delays=_live_delays(net), net=net, model=get_model(),
                       constraints=constraints)
    result["parsed"] = parsed
    result["mode"] = parsed.get("mode", "new")
    result["changes"] = localise_changes(parsed.get("changes"),
                                        profile.language)
    if parsed.get("reply"):
        result["reply"] = parsed["reply"]
    result["profile_used"] = {
        "noise": profile.noise, "crowd": profile.crowd,
        "seat_need": profile.seat_need, "unpredictability": profile.unpredictability,
        "lambda_minutes": profile.lambda_minutes, "language": profile.language,
    }
    result["alerts"] = _live_alerts(net)[:3]
    if not result.get("ok"):
        return JSONResponse(status_code=200, content=result)

    if not result.get("reply"):
        result["reply"] = _compose_reply(parsed, result, profile.language)

    # Everything the next turn needs to understand a follow-up.
    chosen = result["options"][0] if result.get("options") else None
    result["context"] = {
        "origin": result["origin"]["en"],
        "destination": result["destination"]["en"],
        "deadline": result["deadline"],
        "errands": errands,
        "sensitivities": {"noise": profile.noise, "crowd": profile.crowd,
                          "seat_need": profile.seat_need,
                          "unpredictability": profile.unpredictability},
        "lambda_minutes": profile.lambda_minutes,
        "constraints": {k: v for k, v in constraints.items()
                        if k in ("max_transfers", "depart_not_before",
                                 "depart_not_after")},
        "chosen_depart_iso": chosen["depart_iso"] if chosen else None,
        "chosen_signature": [l["line"] for l in chosen["legs"]] if chosen else None,
    }
    return result


def _compose_reply(parsed: Dict[str, Any], result: Dict[str, Any], lang: str) -> Optional[str]:
    """Say what actually happened, including when the answer is 'I could not'.

    A refinement that changes nothing looks broken unless we explain why, and
    the honest reason is usually that the request is already impossible:
    there is no later train, or no step-free route.
    """
    from .i18n import t as T
    if parsed.get("mode") != "refine":
        return None
    from .i18n import norm_lang
    lang = norm_lang(lang)
    relaxed = result.get("constraints_relaxed") or []
    cons = parsed.get("constraints") or {}

    if "depart_shift" in relaxed:
        shift = cons.get("depart_shift_minutes", 0)
        return T(lang, "reply.no_later" if shift > 0 else "reply.no_earlier")
    if "max_transfers" in relaxed:
        return T(lang, "reply.no_direct")

    changes = localise_changes(parsed.get("changes"), lang)
    if changes:
        return T(lang, "reply.applied", changes="; ".join(changes))
    return T(lang, "reply.nothing")


def localise_changes(changes, lang: str):
    """The refinement layer emits (i18n key, params); render them here, where
    the language is known. Plain strings pass through, so the LLM path (which
    already answers in the user's language) still works."""
    from .i18n import t as T
    out = []
    for c in changes or []:
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, (list, tuple)) and c:
            key = c[0]
            params = c[1] if len(c) > 1 and isinstance(c[1], dict) else {}
            out.append(T(lang, key, **params))
    return out


def _build_constraints(parsed: Dict[str, Any], ctx: Optional[dict]) -> Dict[str, Any]:
    """Turn a conversational refinement into planner constraints.

    'later' is relative to the departure the person is looking at, so it needs
    the previous chosen departure; without it the shift has no anchor and is
    dropped rather than guessed.
    """
    out: Dict[str, Any] = {}
    cons = parsed.get("constraints") or {}
    prev_cons = (ctx or {}).get("constraints") or {}

    if cons.get("max_transfers") is not None:
        out["max_transfers"] = int(cons["max_transfers"])
    elif prev_cons.get("max_transfers") is not None:
        out["max_transfers"] = int(prev_cons["max_transfers"])

    shift = cons.get("depart_shift_minutes")
    anchor = (ctx or {}).get("chosen_depart_iso")

    # Constraints accumulate across the conversation. Someone who asked to
    # leave 30 minutes earlier and then says "太吵了" still wants to leave
    # earlier; silently widening the window back out looks like the app forgot.
    if not shift:
        for k in ("depart_not_before", "depart_not_after"):
            if prev_cons.get(k):
                out[k] = prev_cons[k]

    if shift and anchor:
        try:
            base = datetime.fromisoformat(anchor)
        except (ValueError, TypeError):
            base = None
        if base:
            if shift > 0:
                out["depart_not_before"] = (base + timedelta(minutes=int(shift))).isoformat()
            else:
                out["depart_not_after"] = (base + timedelta(minutes=int(shift))).isoformat()

    if cons.get("exclude_signature"):
        out["exclude_signature"] = cons["exclude_signature"]
    return out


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

        if isinstance(payload.get("option"), dict):
            from . import trainer
            model = get_model()
            rates = {lid: model.peak_rate(lid) for lid in model.lines}
            trainer.train(rates, save=True)
            model.reload_learned()

    return {"ok": True, "profile": profiles[user],
            "message": "Thanks. I'll weight your next plan accordingly."}


@app.post("/api/model/train")
def train_model() -> dict:
    from . import trainer
    model = get_model()
    rates = {lid: model.peak_rate(lid) for lid in model.lines}
    learned = trainer.train(rates, save=True)
    model.reload_learned()
    return {"ok": True, "meta": learned.get("_meta"),
            "directional_multipliers": learned.get("directional_multipliers"),
            "noise_bias": learned.get("noise_bias")}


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


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.get("/healthz")
def healthz():
    return {"ok": True, "live_odpt": config.live_mode()}
