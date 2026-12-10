# -*- coding: utf-8 -*-
"""Turns "Otemachi by 10:00, and a pharmacy. Loud trains are hard for me."
into structured trip parameters.

A rule-based parser handles EN/JA/ZH well enough to run the whole app with no
API key. If ANTHROPIC_API_KEY is set, Claude parses first and the rules act as
the fallback, so the app never hard-depends on a model call.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from . import config
from .network import Network, get_network, norm

DEFAULT_ORIGIN = "Shinjuku"

ERRAND_WORDS = {
    "pharmacy": ["pharmacy", "chemist", "drugstore", "薬局", "ドラッグストア", "药店"],
    "cafe": ["cafe", "café", "coffee", "カフェ", "喫茶", "咖啡"],
    "konbini": ["convenience", "konbini", "コンビニ", "便利店"],
    "supermarket": ["supermarket", "groceries", "grocery", "スーパー", "超市"],
    "clinic": ["clinic", "doctor", "hospital", "クリニック", "病院", "诊所", "医院"],
    "post office": ["post office", "post", "郵便局", "邮局"],
}

NOISE_WORDS = ["loud", "noise", "noisy", "sound", "うるさい", "音", "騒音", "吵", "noise-sensitive"]
CROWD_WORDS = ["crowd", "crowded", "packed", "people", "混雑", "人混み", "拥挤", "人多"]
SEAT_WORDS = ["seat", "sit", "standing", "座", "席", "座席", "座位"]
DELAY_WORDS = ["delay", "unpredict", "late", "遅延", "遅れ", "延误", "晚点"]
STRONG = ["very", "really", "extremely", "can't", "cannot", "hard", "awful", "とても", "すごく", "非常", "很", "特别"]


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


def parse_time(text: str, base: Optional[datetime] = None) -> Optional[datetime]:
    """Finds an arrival deadline. Understands 10:00, 10am, 10時, by/までに."""
    t = _nfkc(text)
    base = base or datetime.now()

    day_shift = 0
    if re.search(r"tomorrow|明日|あした|明天", t, re.I):
        day_shift = 1
    elif re.search(r"today|今日|きょう|今天", t, re.I):
        day_shift = 0

    m = re.search(r"(\d{1,2})\s*[:：]\s*(\d{2})", t)
    hour = minute = None
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
    else:
        # 10時 / 10点 / 10 o'clock / 10am
        m = re.search(r"(\d{1,2})\s*(?:時|点|點|am|pm|o'clock)", t, re.I)
        if m:
            hour, minute = int(m.group(1)), 0
            m2 = re.search(r"(\d{1,2})\s*[時点點]\s*(\d{1,2})\s*[分半]?", t)
            if m2:
                hour, minute = int(m2.group(1)), int(m2.group(2))
        else:
            m = re.search(r"(?:by|before|until|まで|までに|前に|之前|以前)\s*(\d{1,2})", t, re.I)
            if m:
                hour, minute = int(m.group(1)), 0
    if hour is None:
        return None

    if re.search(r"\bpm\b|午後|下午|晚上|夕方", t, re.I) and hour < 12:
        hour += 12
    if re.search(r"\bam\b|午前|上午|早上|朝", t, re.I) and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None

    out = base.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=day_shift)
    if day_shift == 0 and out <= base:
        out += timedelta(days=1)
    return out


def find_stations(text: str, net: Network) -> List[str]:
    """Longest-match station names in the text, in the order they appear."""
    t = _nfkc(text)
    tl = t.lower()
    hits: List[Tuple[int, int, str]] = []
    for st in net.known_stations():
        for cand in (st["en"], st["ja"]):
            if not cand or len(cand) < 2:
                continue
            c = cand.lower()
            idx = tl.find(c)
            if idx == -1 and cand == st["en"]:
                # try without hyphens, e.g. "Omote sando"
                c2 = c.replace("-", " ")
                idx = tl.find(c2)
                if idx != -1:
                    c = c2
            if idx != -1:
                hits.append((idx, len(c), st["en"]))
    hits.sort(key=lambda x: (x[0], -x[1]))
    out: List[str] = []
    covered: List[Tuple[int, int]] = []
    for idx, ln, name in hits:
        if any(idx >= a and idx + ln <= b for a, b in covered):
            continue
        if name in out:
            continue
        out.append(name)
        covered.append((idx, idx + ln))
    return out


def find_errands(text: str) -> List[str]:
    t = _nfkc(text).lower()
    out = []
    for kind, words in ERRAND_WORDS.items():
        if any(w.lower() in t for w in words):
            out.append(kind)
    return out


def sensitivities(text: str) -> Dict[str, float]:
    """Only returns keys the text actually mentions, so stated profile wins."""
    t = _nfkc(text).lower()
    strong = any(w.lower() in t for w in STRONG)
    out: Dict[str, float] = {}
    if any(w in t for w in NOISE_WORDS):
        out["noise"] = 0.9 if strong else 0.75
    if any(w in t for w in CROWD_WORDS):
        out["crowd"] = 0.9 if strong else 0.75
    if any(w in t for w in SEAT_WORDS):
        out["seat_need"] = 0.85
    if any(w in t for w in DELAY_WORDS):
        out["unpredictability"] = 0.85
    return out


def detect_language(text: str) -> str:
    t = _nfkc(text)
    if re.search(r"[぀-ヿ]", t):
        return "ja"
    if re.search(r"[一-鿿]", t) and not re.search(r"[぀-ヿ]", t):
        return "zh"
    return "en"


def rule_parse(text: str, net: Optional[Network] = None,
               now: Optional[datetime] = None) -> dict:
    net = net or get_network()
    stations = find_stations(text, net)
    deadline = parse_time(text, now)

    origin = destination = None
    t = _nfkc(text)

    # "from X to Y" in each language. Non-greedy and anchored on the marker,
    # otherwise "西船橋から大手町へ" matches as one blob and the order flips.
    PAIRS = [
        r"from\s+([A-Za-z぀-鿿\-' ]{2,30}?)\s+to\s+([A-Za-z぀-鿿\-' ]{2,30})",
        r"([^\s、。,，]{2,14}?)\s*から\s*([^\s、。,，]{2,14}?)\s*(?:へ|まで|に|行)",
        r"(?:从|從)?\s*([^\s、。,，]{2,14}?)\s*(?:到|去|往)\s*([^\s、。,，]{2,14})",
    ]
    for pat in PAIRS:
        m = re.search(pat, t, re.I)
        if not m:
            continue
        a = find_stations(m.group(1), net)
        b = find_stations(m.group(2), net)
        if a and b and a[0] != b[0]:
            origin, destination = a[0], b[0]
            break
        if b and not destination:
            destination = b[0]
        if a and not origin:
            origin = a[0]
        if origin and destination:
            break

    # destination only: "大手町まで" / "大手町へ" -- take the station immediately
    # before the marker, not everything from the start of the sentence
    if destination is None:
        for mj in re.finditer(r"([^\s、。,，]{2,12}?)\s*(?:まで|へ|に着|に行)", t):
            b = find_stations(mj.group(1), net)
            if b:
                destination = b[-1]
                break

    if destination is None and stations:
        destination = stations[-1] if len(stations) > 1 else stations[0]
    if origin is None:
        for s in stations:
            if s != destination:
                origin = s
                break
    if origin is None:
        origin = DEFAULT_ORIGIN

    return {
        "origin": origin,
        "destination": destination,
        "deadline": deadline.isoformat() if deadline else None,
        "errands": find_errands(text),
        "sensitivities": sensitivities(text),
        "language": detect_language(text),
        "parser": "rules",
    }


# --------------------------------------------------------------- Claude parse
SYSTEM = """You extract trip parameters for a Tokyo transit planner that optimises for
sensory load, not speed. Reply with JSON only, no prose.

Schema:
{"origin": station name or null,
 "destination": station name or null,
 "deadline": "HH:MM" 24h or null,
 "day": "today" | "tomorrow" | null,
 "errands": ["pharmacy","cafe","konbini","supermarket","clinic","post office"],
 "sensitivities": {"noise": 0..1, "crowd": 0..1, "seat_need": 0..1, "unpredictability": 0..1},
 "language": "en"|"ja"|"zh"}

Only include a sensitivity the user actually expresses. Station names must be
romanised Tokyo Metro / Toei station names, e.g. "Shinjuku", "Otemachi",
"Kudanshita". If the user gives no origin, leave it null."""


def _strip_fence(raw: str) -> str:
    return re.sub(r"^```(?:json)?|```$", "", (raw or "").strip(), flags=re.M).strip()


def _call_claude(text: str) -> Optional[dict]:
    if not config.ANTHROPIC_API_KEY:
        return None
    try:
        import requests
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": config.ANTHROPIC_API_KEY,
                     "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": config.ANTHROPIC_MODEL, "max_tokens": 600,
                  "system": SYSTEM,
                  "messages": [{"role": "user", "content": text}]},
            timeout=25)
        if r.status_code != 200:
            return None
        blocks = r.json().get("content", [])
        raw = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return json.loads(_strip_fence(raw))
    except Exception:
        return None


def _call_gemini(text: str) -> Optional[dict]:
    if not config.GEMINI_API_KEY:
        return None
    try:
        import requests
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               "%s:generateContent" % config.GEMINI_MODEL)
        r = requests.post(
            url,
            headers={"content-type": "application/json",
                     "x-goog-api-key": config.GEMINI_API_KEY},
            json={
                "systemInstruction": {"parts": [{"text": SYSTEM}]},
                "contents": [{"role": "user", "parts": [{"text": text}]}],
                "generationConfig": {"temperature": 0,
                                     "responseMimeType": "application/json",
                                     "maxOutputTokens": 600},
            },
            timeout=25)
        if r.status_code != 200:
            return None
        cands = r.json().get("candidates") or []
        if not cands:
            return None
        parts = (cands[0].get("content") or {}).get("parts") or []
        raw = "".join(p.get("text", "") for p in parts)
        return json.loads(_strip_fence(raw))
    except Exception:
        return None


def probe(text: str = "Otemachi by 10:00, loud trains are hard") -> dict:
    """Actually call each configured provider and report what happened.

    The parse path swallows errors and falls back to rules on purpose, so a
    wrong model name or a rejected key looks exactly like "no key configured".
    This makes the difference visible instead of silent.
    """
    import time as _time
    out = {"configured": config.llm_order(), "providers": []}
    for name in config.llm_order():
        entry = {"provider": name, "model": (config.GEMINI_MODEL if name == "gemini"
                                             else config.ANTHROPIC_MODEL)}
        started = _time.time()
        try:
            if name == "gemini":
                status, body = _raw_gemini(text)
            else:
                status, body = _raw_claude(text)
            entry["http_status"] = status
            entry["ok"] = status == 200
            if status != 200:
                # keep the provider's own message, which says things like
                # "model not found" or "API key not valid"
                entry["error"] = str(body)[:300]
            else:
                entry["parsed_sample"] = str(body)[:200]
        except Exception as e:
            entry["ok"] = False
            entry["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
        entry["ms"] = int((_time.time() - started) * 1000)
        out["providers"].append(entry)
    out["ok"] = any(p.get("ok") for p in out["providers"])
    out["effective_parser"] = "+".join(
        [p["provider"] for p in out["providers"] if p.get("ok")] + ["rules"])
    return out


def _raw_gemini(text: str):
    import requests
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           "%s:generateContent" % config.GEMINI_MODEL)
    r = requests.post(
        url,
        headers={"content-type": "application/json",
                 "x-goog-api-key": config.GEMINI_API_KEY},
        json={"systemInstruction": {"parts": [{"text": SYSTEM}]},
              "contents": [{"role": "user", "parts": [{"text": text}]}],
              "generationConfig": {"temperature": 0,
                                   "responseMimeType": "application/json",
                                   "maxOutputTokens": 600}},
        timeout=25)
    if r.status_code != 200:
        return r.status_code, r.text
    cands = r.json().get("candidates") or []
    parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
    return 200, "".join(p.get("text", "") for p in parts)


def _raw_claude(text: str):
    import requests
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": config.ANTHROPIC_API_KEY,
                 "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": config.ANTHROPIC_MODEL, "max_tokens": 600,
              "system": SYSTEM, "messages": [{"role": "user", "content": text}]},
        timeout=25)
    if r.status_code != 200:
        return r.status_code, r.text
    blocks = r.json().get("content", [])
    return 200, "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


def llm_parse(text: str, now: Optional[datetime] = None) -> Optional[dict]:
    """Try configured providers in order; None if all are absent or fail."""
    callers = {"claude": _call_claude, "gemini": _call_gemini}
    used = None
    d = None
    for name in config.llm_order():
        d = callers[name](text)
        if d is not None:
            used = name
            break
    if d is None:
        return None

    base = now or datetime.now()
    deadline = None
    if d.get("deadline"):
        dl = parse_time(str(d["deadline"]), base)
        if dl and d.get("day") == "tomorrow" and dl.date() == base.date():
            dl += timedelta(days=1)
        deadline = dl
    sens = d.get("sensitivities") or {}
    if not isinstance(sens, dict):
        sens = {}
    sens = {k: max(0.0, min(1.0, float(v))) for k, v in sens.items()
            if k in ("noise", "crowd", "seat_need", "unpredictability")
            and isinstance(v, (int, float))}
    return {
        "origin": d.get("origin") or None,
        "destination": d.get("destination") or None,
        "deadline": deadline.isoformat() if deadline else None,
        "errands": [e for e in (d.get("errands") or []) if isinstance(e, str)],
        "sensitivities": sens,
        "language": d.get("language") or detect_language(text),
        "parser": used or "llm",
    }


def parse(text: str, net: Optional[Network] = None,
          now: Optional[datetime] = None) -> dict:
    """An LLM first when one is configured; the rules are always the net."""
    net = net or get_network()
    rules = rule_parse(text, net, now)
    ai = llm_parse(text, now)
    if not ai:
        return rules
    # fill any gap the model left from the rule parse
    for k in ("origin", "destination", "deadline"):
        if not ai.get(k):
            ai[k] = rules.get(k)
    if not ai.get("errands"):
        ai["errands"] = rules["errands"]
    merged = dict(rules["sensitivities"])
    merged.update(ai.get("sensitivities") or {})
    ai["sensitivities"] = merged
    # the model may invent a station: keep it only if we know it
    for k in ("origin", "destination"):
        if ai.get(k) and not net.station_nodes(ai[k]):
            ai[k] = rules.get(k)
    return ai
