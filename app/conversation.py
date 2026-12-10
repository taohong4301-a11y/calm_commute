# -*- coding: utf-8 -*-
"""Multi-turn conversation: understanding a follow-up in the light of the last plan.

The first message is a full request ("Otemachi by 10:00, loud trains are hard").
What makes it feel like a conversation is the second one: "晚一点出发",
"有没有不用换乘的", "too early", "太吵了换一个". Those only mean anything
relative to the plan already on screen.

So a turn is either:
  * a NEW request      -> parse from scratch (nlp.parse)
  * a REFINEMENT       -> start from the previous parameters and adjust

Deciding which is itself a judgement, so we make it explicitly and cheaply:
a follow-up that names no station and no absolute time, but does contain an
adjustment word, is a refinement. Everything else restarts.

Rules handle the common refinements in EN/JA/ZH with no API key. When a model
is configured it runs first and the rules remain the fallback.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from . import config
from .network import Network
from .nlp import SYSTEM, _strip_fence, detect_language, find_stations, parse, parse_time

# ----------------------------------------------------------------- patterns
LATER = ["晚一点", "晚点", "迟一点", "遅く", "遅め", "later", "後で", "もっと遅",
         "晚一些", "推迟", "延后"]
EARLIER = ["早一点", "早点", "早一些", "早め", "早く", "earlier", "もっと早",
           "提前", "太晚"]
AVOID_TRANSFER = ["不换乘", "不用换乘", "直达", "乗り換えなし", "乗換なし", "直通",
                  "no transfer", "without transfer", "direct", "一本で"]
CALMER = ["更安静", "再安静", "太吵", "太吵了", "太挤", "更静か", "もっと静か",
          "うるさい", "混みすぎ", "calmer", "quieter", "too loud", "too crowded",
          "安静一点", "静かな"]
FASTER = ["太慢", "更快", "快一点", "もっと早く着", "faster", "too slow", "快点",
          "时间太长", "太久"]
ANOTHER = ["换一个", "别的", "其他", "другой", "他の", "別の", "another", "other",
           "different", "换个", "再来一个"]
SEAT = ["想坐", "要坐", "坐下", "座りたい", "座れる", "seat", "sit down", "想要座位"]

# "晚20分钟" / "20分遅く" / "20 minutes later"
NUM_MIN = re.compile(r"(\d{1,3})\s*(?:分|分钟|minutes?|mins?|min)")

# A number can carry the direction on its own: "早20分钟", "20分遅く".
# Without this, "早20分钟" matched no keyword and was taken as a new request,
# because the word lists only held "早一点" / "早点" style phrasings.
SHIFT_RE = re.compile(
    r"(?P<before>早|提前|晚|迟|推迟|延后|遅|後)\s*(?P<n1>\d{1,3})\s*(?:分钟|分|minutes?|mins?|min)"
    r"|(?P<n2>\d{1,3})\s*(?:分钟|分|minutes?|mins?|min)\s*(?P<after>早|遅|後|later|earlier|晚|迟)",
    re.I)
EARLIER_MARKS = ("早", "提前", "earlier")


def _n(s: str) -> str:
    return unicodedata.normalize("NFKC", (s or "")).lower()


# "半小时" / "半个小时" / "半時間" / "half an hour" carry no digits at all.
HALF_RE = re.compile(r"(?P<mark>早|提前|晚|迟|推迟|延后|遅|後)?\s*"
                     r"(?:半个?小时|半時間|half an hour|half hour)", re.I)


def shift_from_text(text: str):
    """(direction, minutes) or None. direction is -1 earlier, +1 later."""
    t = _n(text)
    h = HALF_RE.search(t)
    if h:
        mark = h.group("mark") or ""
        if not mark:
            mark = "早" if _has(text, EARLIER) else ""
        return (-1 if any(k in mark for k in EARLIER_MARKS) else 1), 30
    m = SHIFT_RE.search(t)
    if not m:
        return None
    mark = m.group("before") or m.group("after") or ""
    n = m.group("n1") or m.group("n2")
    try:
        minutes = int(n)
    except (TypeError, ValueError):
        return None
    if not 1 <= minutes <= 180:
        return None
    return (-1 if any(k in mark for k in EARLIER_MARKS) else 1), minutes


def _has(text: str, words) -> bool:
    t = _n(text)
    return any(_n(w) in t for w in words)


def looks_like_refinement(text: str, prev: Optional[dict], net: Network) -> bool:
    """A follow-up only counts as a refinement if there IS something to refine
    and the message does not look like a fresh request."""
    if not prev or not prev.get("destination"):
        return False
    # naming a station, or giving an absolute time, means a new request
    if find_stations(text, net):
        return False
    if shift_from_text(text):
        return True
    if parse_time(text) is not None and not _has(text, LATER + EARLIER):
        return False
    return _has(text, LATER + EARLIER + AVOID_TRANSFER + CALMER + FASTER + ANOTHER + SEAT)


# -------------------------------------------------------------------- rules
def refine_rules(text: str, prev: dict, now: Optional[datetime] = None) -> dict:
    """Apply a follow-up to the previous parameters. Returns the new params
    plus `changes`, a list of short human-readable descriptions."""
    out = {
        "origin": prev.get("origin"),
        "destination": prev.get("destination"),
        "deadline": prev.get("deadline"),
        "errands": list(prev.get("errands") or []),
        "sensitivities": dict(prev.get("sensitivities") or {}),
        "profile_delta": {},
        "constraints": dict(prev.get("constraints") or {}),
        "changes": [],          # (i18n key, params) pairs, localised later
        "language": detect_language(text),
        "parser": "rules-refine",
    }
    sens = out["sensitivities"]
    delta = out["profile_delta"]
    changes = out["changes"]

    m = NUM_MIN.search(_n(text))
    minutes = int(m.group(1)) if m else 15

    # --- departure window -------------------------------------------------
    explicit = shift_from_text(text)
    if explicit:
        direction, minutes = explicit
    elif _has(text, LATER):
        direction = 1
    elif _has(text, EARLIER):
        direction = -1
    else:
        direction = 0

    if direction:
        out["constraints"]["depart_shift_minutes"] = \
            int(out["constraints"].get("depart_shift_minutes", 0)) + direction * minutes
        changes.append(("change.later" if direction > 0 else "change.earlier",
                        {"min": minutes}))

    # --- transfers --------------------------------------------------------
    if _has(text, AVOID_TRANSFER):
        out["constraints"]["max_transfers"] = 0
        changes.append(("change.no_transfers", {}))

    # --- the calm / time trade-off ---------------------------------------
    if _has(text, CALMER):
        delta["lambda_minutes"] = +15
        if _has(text, ["吵", "うるさい", "loud", "noise", "noisy"]):
            sens["noise"] = min(1.0, float(sens.get("noise", 0.8)) + 0.1)
            changes.append(("change.noise", {}))
        if _has(text, ["挤", "混", "crowd", "packed"]):
            sens["crowd"] = min(1.0, float(sens.get("crowd", 0.65)) + 0.1)
            changes.append(("change.crowd", {}))
        if not changes:
            changes.append(("change.calmer", {}))
    if _has(text, FASTER):
        delta["lambda_minutes"] = -15
        changes.append(("change.faster", {}))

    if _has(text, SEAT):
        sens["seat_need"] = min(1.0, float(sens.get("seat_need", 0.6)) + 0.15)
        changes.append(("change.seat", {}))

    # --- just show me something else --------------------------------------
    if _has(text, ANOTHER) and not changes:
        out["constraints"]["exclude_signature"] = prev.get("chosen_signature")
        changes.append(("change.another", {}))

    return out


# ---------------------------------------------------------------------- LLM
REFINE_SYSTEM = """You update the parameters of a Tokyo trip plan after a follow-up message.
The planner optimises for sensory load (noise, crowding, transfers, delays), not speed.

You get PREVIOUS (the parameters behind the plan currently on screen) and the user's
new message. Return JSON only, no prose:

{"origin": station or null,
 "destination": station or null,
 "deadline": "HH:MM" 24h or null,
 "errands": [...],
 "sensitivities": {"noise":0..1,"crowd":0..1,"seat_need":0..1,"unpredictability":0..1},
 "constraints": {"depart_shift_minutes": int, "max_transfers": int or null},
 "profile_delta": {"lambda_minutes": int},
 "changes": ["short phrase describing each change"],
 "reply": "one short friendly sentence, in the user's language, saying what you changed",
 "is_new_request": true|false}

Rules:
- Carry forward anything the user did not change. Never invent a new destination.
- "later"/"晚一点"/"遅く" -> constraints.depart_shift_minutes positive.
- "calmer"/"太吵" -> raise the relevant sensitivity and profile_delta.lambda_minutes +15.
- "faster"/"太慢" -> profile_delta.lambda_minutes -15.
- "no transfers"/"不换乘" -> constraints.max_transfers = 0.
- Set is_new_request true only if the user is asking about a genuinely different trip.
- Station names must be romanised Tokyo Metro / Toei names, e.g. "Otemachi"."""


def _call_llm(system: str, user: str) -> Optional[dict]:
    from .nlp import _call_claude, _call_gemini
    callers = {"claude": _call_claude, "gemini": _call_gemini}
    for name in config.llm_order():
        try:
            fn = callers[name]
        except KeyError:
            continue
        # reuse the provider callers by swapping the system prompt in
        d = _call_with_system(fn, system, user, name)
        if d is not None:
            d["parser"] = name + "-refine"
            return d
    return None


def _call_with_system(fn, system: str, user: str, name: str) -> Optional[dict]:
    """The provider helpers in nlp.py bake in the parse prompt, so for the
    refinement prompt we call the APIs directly with the same plumbing."""
    import requests
    try:
        if name == "gemini":
            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   "%s:generateContent" % config.GEMINI_MODEL)
            r = requests.post(
                url,
                headers={"content-type": "application/json",
                         "x-goog-api-key": config.GEMINI_API_KEY},
                json={"systemInstruction": {"parts": [{"text": system}]},
                      "contents": [{"role": "user", "parts": [{"text": user}]}],
                      "generationConfig": {"temperature": 0,
                                           "responseMimeType": "application/json",
                                           "maxOutputTokens": 700}},
                timeout=25)
            if r.status_code != 200:
                return None
            cands = r.json().get("candidates") or []
            if not cands:
                return None
            parts = (cands[0].get("content") or {}).get("parts") or []
            return json.loads(_strip_fence("".join(p.get("text", "") for p in parts)))
        if name == "claude":
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": config.ANTHROPIC_API_KEY,
                         "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": config.ANTHROPIC_MODEL, "max_tokens": 700,
                      "system": system,
                      "messages": [{"role": "user", "content": user}]},
                timeout=25)
            if r.status_code != 200:
                return None
            blocks = r.json().get("content", [])
            raw = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            return json.loads(_strip_fence(raw))
    except Exception:
        return None
    return None


def refine_llm(text: str, prev: dict, now: Optional[datetime] = None) -> Optional[dict]:
    payload = json.dumps({
        "PREVIOUS": {k: prev.get(k) for k in
                     ("origin", "destination", "deadline", "errands",
                      "sensitivities", "constraints")},
        "MESSAGE": text,
        "NOW": (now or datetime.now()).strftime("%Y-%m-%d %H:%M"),
    }, ensure_ascii=False)
    d = _call_llm(REFINE_SYSTEM, payload)
    if not d:
        return None

    base = now or datetime.now()
    deadline = prev.get("deadline")
    if d.get("deadline"):
        dl = parse_time(str(d["deadline"]), base)
        if dl:
            deadline = dl.isoformat()

    sens = d.get("sensitivities") or {}
    if not isinstance(sens, dict):
        sens = {}
    sens = {k: max(0.0, min(1.0, float(v))) for k, v in sens.items()
            if k in ("noise", "crowd", "seat_need", "unpredictability")
            and isinstance(v, (int, float))}

    cons = d.get("constraints") or {}
    if not isinstance(cons, dict):
        cons = {}
    clean_cons = {}
    if isinstance(cons.get("depart_shift_minutes"), (int, float)):
        clean_cons["depart_shift_minutes"] = int(max(-120, min(120, cons["depart_shift_minutes"])))
    if isinstance(cons.get("max_transfers"), (int, float)):
        clean_cons["max_transfers"] = int(max(0, min(4, cons["max_transfers"])))

    pd = d.get("profile_delta") or {}
    delta = {}
    if isinstance(pd.get("lambda_minutes"), (int, float)):
        delta["lambda_minutes"] = int(max(-60, min(60, pd["lambda_minutes"])))

    return {
        "origin": d.get("origin") or prev.get("origin"),
        "destination": d.get("destination") or prev.get("destination"),
        "deadline": deadline,
        "errands": d.get("errands") if isinstance(d.get("errands"), list) else prev.get("errands") or [],
        "sensitivities": sens,
        "constraints": clean_cons,
        "profile_delta": delta,
        "changes": [c for c in (d.get("changes") or []) if isinstance(c, str)][:5],
        "reply": d.get("reply") if isinstance(d.get("reply"), str) else None,
        "is_new_request": bool(d.get("is_new_request")),
        "language": d.get("language") or detect_language(text),
        "parser": d.get("parser", "llm-refine"),
    }


# ------------------------------------------------------------------ public
def interpret(text: str, prev: Optional[dict], net: Network,
              now: Optional[datetime] = None) -> dict:
    """Work out what this message means, given what is already on screen."""
    now = now or datetime.now()

    if prev and prev.get("destination"):
        ai = refine_llm(text, prev, now)
        if ai and not ai.get("is_new_request"):
            if ai.get("changes") or ai.get("constraints") or ai.get("profile_delta"):
                ai["mode"] = "refine"
                return ai
        if ai is None and looks_like_refinement(text, prev, net):
            r = refine_rules(text, prev, now)
            r["mode"] = "refine"
            r["reply"] = None
            return r

    fresh = parse(text, net, now)
    fresh.setdefault("constraints", {})
    fresh.setdefault("profile_delta", {})
    fresh.setdefault("changes", [])
    fresh["reply"] = None
    fresh["mode"] = "new"
    return fresh
