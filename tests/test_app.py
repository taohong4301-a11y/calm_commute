# -*- coding: utf-8 -*-
"""Tests for the parts that are easy to get quietly wrong.

Run:  python tests/test_app.py        (no pytest needed)
      python -m pytest tests          (works too)
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.congestion import get_model, load_band                      # noqa: E402
from app.network import get_network                                  # noqa: E402
from app.nlp import parse_time, rule_parse                           # noqa: E402
from app.planner import plan                                         # noqa: E402
from app.sensory import Profile, pareto_front, score, within_budget  # noqa: E402

NET = get_network()
MODEL = get_model()
FAILS = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s  %s" % (name, detail))
        FAILS.append(name)


# ---------------------------------------------------------------- network
def test_network():
    print("network")
    check("full Metro + Toei network loaded", len(NET.lines) == 16, str(len(NET.lines)))
    check("339 stations", sum(len(l["stations"]) for l in NET.lines.values()) == 339,
          str(sum(len(l["stations"]) for l in NET.lines.values())))
    check("every line is basic or ccby tier",
          all(l.get("licence") in ("basic", "ccby") for l in NET.lines.values()))
    check("Tokyo Metro is routable",
          NET.line_allowed("odpt.Railway:TokyoMetro.Marunouchi"))
    check("Toei Oedo is present", "odpt.Railway:Toei.Oedo" in NET.lines)
    check("per-hop times are present",
          all(l.get("hop_seconds_list") for l in NET.lines.values()))

    # centrality: the CBD must outrank the suburbs
    ote = max(NET.centrality.get(n, 0) for n in NET.station_nodes("Otemachi"))
    nfb = max(NET.centrality.get(n, 0) for n in NET.station_nodes("Nishi-funabashi"))
    check("Otemachi is more central than Nishi-funabashi", ote > nfb, "%.2f vs %.2f" % (ote, nfb))
    check("Otemachi centrality is 1.0", abs(ote - 1.0) < 1e-6)


def test_routes():
    print("routing")
    rs = NET.routes("Shinjuku", "Otemachi")
    check("finds routes Shinjuku->Otemachi", len(rs) >= 2, str(len(rs)))
    sigs = {r.line_signature for r in rs}
    check("routes are structurally distinct", len(sigs) == len(rs))
    check("a direct Marunouchi route exists",
          any(r.line_signature == ("odpt.Railway:TokyoMetro.Marunouchi",) for r in rs))
    check("no route uses a challenge-tier line",
          all(NET.line_allowed(l) for r in rs for l in r.line_signature))
    # stations that were missing from the old 8-line subset
    for a, b in [("Roppongi", "Otemachi"), ("Ueno", "Shinjuku"), ("Oshiage", "Shinjuku")]:
        check("routes %s -> %s" % (a, b), len(NET.routes(a, b)) >= 1)
    # journey times should land near published figures on the calibrated lines
    for a, b, pub, tol in [("Nishi-funabashi", "Otemachi", 33, 4),
                           ("Shibuya", "Asakusa", 32, 4),
                           ("Shinjuku", "Daimon", 20, 4)]:
        r = NET.routes(a, b)[0]
        got = round(r.total_seconds / 60)
        check("%s->%s is within %d min of published %d" % (a, b, tol, pub),
              abs(got - pub) <= tol, "got %d" % got)
    check("unknown station yields no route", NET.routes("Nowhere", "Otemachi") == [])


# -------------------------------------------------------------- congestion
def test_congestion():
    print("congestion model")
    lid = "odpt.Railway:TokyoMetro.Tozai"
    peak = MODEL.crowding(lid, 1.0, datetime(2026, 12, 11, 8, 30))
    noon = MODEL.crowding(lid, 1.0, datetime(2026, 12, 11, 12, 30))
    check("peak is busier than midday", peak > noon, "%.2f vs %.2f" % (peak, noon))

    central = MODEL.crowding(lid, 1.0, datetime(2026, 12, 11, 8, 30))
    outer = MODEL.crowding(lid, 0.15, datetime(2026, 12, 11, 8, 30))
    check("central segments busier than outer", central > outer)

    wk = MODEL.crowding(lid, 1.0, datetime(2026, 12, 11, 8, 30), weekend=False)
    we = MODEL.crowding(lid, 1.0, datetime(2026, 12, 12, 8, 30), weekend=True)
    check("weekday peak busier than weekend", wk > we)

    # the step-free requirement: no cliff at the hour boundary
    a = MODEL.time_factor(datetime(2026, 12, 11, 6, 55))
    b = MODEL.time_factor(datetime(2026, 12, 11, 7, 0))
    check("time factor is continuous across the hour", abs(a - b) < 0.12,
          "%.3f vs %.3f" % (a, b))

    # end cars calmer than middle cars
    ends = MODEL.car_factor(1, 10)
    mid = MODEL.car_factor(5, 10)
    check("end cars are calmer than middle cars", ends < mid)
    check("seat chance falls as crowding rises",
          MODEL.seat_chance(0.1) > MODEL.seat_chance(0.8))
    check("bands are ordered",
          load_band(0.1) == "low" and load_band(0.5) == "medium" and load_band(0.9) == "high")


# ------------------------------------------------------------------ scoring
def test_scoring():
    print("scoring")
    it = NET.routes("Shinjuku", "Otemachi")[0]
    dep = datetime(2026, 12, 11, 8, 30)
    dl = datetime(2026, 12, 11, 10, 0)

    sensitive = score(it, dep, Profile(noise=1.0, crowd=1.0, seat_need=1.0), MODEL, deadline=dl)
    relaxed = score(it, dep, Profile(noise=0.0, crowd=0.0, seat_need=0.0,
                                     unpredictability=0.0), MODEL, deadline=dl)
    check("a more sensitive profile reports more load",
          sensitive.load > relaxed.load, "%.2f vs %.2f" % (sensitive.load, relaxed.load))
    check("load stays within 0..1", 0.0 <= sensitive.load <= 1.0)
    check("commitment is measured against the deadline",
          sensitive.commitment_minutes == 90, str(sensitive.commitment_minutes))

    # Pareto: nothing on the front is beaten on both axes at once
    cands = [score(it, dep + timedelta(minutes=5 * i), Profile(), MODEL, deadline=dl)
             for i in range(12)]
    front = pareto_front(cands)
    bad = [a for a in front for b in cands
           if b is not a and b.commitment_minutes <= a.commitment_minutes
           and b.load <= a.load
           and (b.commitment_minutes < a.commitment_minutes or b.load < a.load)]
    check("Pareto front contains no dominated option", not bad)

    budget = within_budget(cands, 10)
    least = min(c.commitment_minutes for c in cands)
    check("budget filter respects the stated trade",
          all(c.commitment_minutes <= least + 10 for c in budget))


# ------------------------------------------------------------------ planner
def test_plan():
    print("planner")
    p = Profile(noise=0.9, crowd=0.75, seat_need=0.8, lambda_minutes=40)
    r = plan("Shinjuku", "Otemachi", datetime(2026, 12, 11, 10, 0), p, errands=["pharmacy"])
    check("plan succeeds", r["ok"])
    check("returns up to 3 options", 1 <= len(r["options"]) <= 3, str(len(r["options"])))

    sigs = [(o["depart"], tuple(l["line"] for l in o["legs"])) for o in r["options"]]
    check("options are all different", len(set(sigs)) == len(sigs), str(sigs))

    dl = datetime.fromisoformat(r["deadline"])
    check("every option arrives before the deadline",
          all(datetime.fromisoformat(o["arrive_iso"]) <= dl for o in r["options"]))
    check("chart has bars", len(r["chart"]["bars"]) > 5)
    check("timeline starts at home", r["timeline"][0]["title"] in ("Leave home", "家を出る"))
    check("errand is placed", any("Pharmacy" in s["title"] for s in r["timeline"]))

    # a deadline outside service hours must fail cleanly, not offer a 3am train
    night = plan("Nishi-funabashi", "Otemachi", datetime(2026, 12, 11, 3, 30), p)
    check("night-time deadline is refused",
          night["ok"] is False and night.get("error") == "outside_service_hours",
          str(night.get("error")))

    # and no option anywhere may be scheduled outside service hours
    early = plan("Nishi-funabashi", "Otemachi", datetime(2026, 12, 11, 6, 30), p)
    if early["ok"]:
        hours = [datetime.fromisoformat(o["depart_iso"]).hour for o in early["options"]]
        check("no option departs before the first train", all(h >= 5 for h in hours), str(hours))
    else:
        check("early plan handled", True)

    # an unroutable destination fails cleanly too
    nowhere = plan("Shinjuku", "Nowhere-at-all", datetime(2026, 12, 11, 10, 0), p)
    check("unknown destination fails cleanly",
          nowhere["ok"] is False and "message" in nowhere)

    # the lambda slider must actually move the recommendation
    r_small = plan("Nishi-funabashi", "Otemachi", datetime(2026, 12, 11, 9, 0),
                   Profile(noise=.9, crowd=.8, seat_need=.8, lambda_minutes=10))
    r_big = plan("Nishi-funabashi", "Otemachi", datetime(2026, 12, 11, 9, 0),
                 Profile(noise=.9, crowd=.8, seat_need=.8, lambda_minutes=90))
    check("a bigger time budget allows an earlier, calmer departure",
          r_big["options"][0]["depart"] != r_small["options"][0]["depart"],
          "%s vs %s" % (r_big["options"][0]["depart"], r_small["options"][0]["depart"]))


# ---------------------------------------------------------------- language
def test_parser():
    print("text parsing")
    now = datetime(2026, 12, 10, 20, 0)
    cases = [
        ("西船橋から大手町へ9時までに。座りたいです", "Nishi-funabashi", "Otemachi", "09:00"),
        ("新宿から九段下へ8時45分までに。混雑がとてもつらい", "Shinjuku", "Kudanshita", "08:45"),
        ("明日、大手町に10時までに着きたい。うるさい電車がつらいです。", None, "Otemachi", "10:00"),
        ("from Shinjuku to Kudanshita by 8:45", "Shinjuku", "Kudanshita", "08:45"),
        ("Tomorrow I must be at Otemachi by 10:00, and a pharmacy.", None, "Otemachi", "10:00"),
        ("我明天早上要去大手町，10点前到", None, "Otemachi", "10:00"),
        ("从西船橋到大手町，9点前到", "Nishi-funabashi", "Otemachi", "09:00"),
        ("Nishi-funabashi to Otemachi by 9:00, I need a seat",
         "Nishi-funabashi", "Otemachi", "09:00"),
    ]
    for txt, o, d, hhmm in cases:
        got = rule_parse(txt, NET, now)
        ok = got["destination"] == d
        if o:
            ok = ok and got["origin"] == o
        if hhmm:
            ok = ok and got["deadline"] and got["deadline"][11:16] == hhmm
        check("parse: %s" % txt[:34], ok,
              "origin=%s dest=%s deadline=%s" % (got["origin"], got["destination"],
                                                 got["deadline"]))

    check("pm is understood",
          parse_time("明天下午3点", now).hour == 15)
    check("no time means no deadline", parse_time("just somewhere nice", now) is None)

    check("errand detected", "pharmacy" in rule_parse("Otemachi, pharmacy", NET, now)["errands"])
    check("noise sensitivity detected",
          rule_parse("Otemachi by 10, loud trains are hard", NET, now)["sensitivities"].get("noise", 0) > 0.5)


def test_i18n():
    print("japanese output")
    r = plan("Shinjuku", "Otemachi", datetime(2026, 12, 11, 8, 45),
             Profile(noise=.9, seat_need=.8, lambda_minutes=40, language="ja"))
    check("plan succeeds in ja", r["ok"])
    blob = " ".join([o["detail"] + o["note"] for o in r["options"]])
    blob += " ".join([s["title"] + s["note"] for s in r["timeline"]])
    check("japanese output contains kana/kanji", any("぀" <= c <= "鿿" for c in blob))
    check("no doubled line suffix", "線線" not in blob)
    check("timeline is japanese", r["timeline"][0]["title"] == "家を出る")




def test_conversation():
    print("conversation")
    from app.conversation import interpret, shift_from_text
    now = datetime(2026, 12, 10, 20, 0)
    prev = {"origin": "Shinjuku", "destination": "Otemachi",
            "deadline": "2026-12-11T10:00:00", "errands": [],
            "sensitivities": {}, "constraints": {}}

    # a number can carry the direction on its own, in three languages
    for text, want in [("早20分钟", (-1, 20)), ("晚30分钟", (1, 30)),
                       ("20分遅く", (1, 20)), ("15 minutes later", (1, 15)),
                       ("早半小时", (-1, 30)), ("推迟半个小时", (1, 30))]:
        check("shift %s" % text, shift_from_text(text) == want,
              str(shift_from_text(text)))

    # refinements are recognised, new requests are not mistaken for them
    for text, mode in [("晚一点出发", "refine"), ("有没有不用换乘的", "refine"),
                       ("太吵了", "refine"), ("想坐下", "refine"),
                       ("早半小时出发", "refine"),
                       ("去新宿", "new"), ("大手町10点到", "new")]:
        got = interpret(text, prev, NET, now)
        check("mode %s -> %s" % (text, mode), got["mode"] == mode, got["mode"])

    check("no previous plan means no refinement",
          interpret("晚一点", None, NET, now)["mode"] == "new")


def test_api_conversation():
    print("conversation over the API")
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)

    d = c.post("/api/plan", json={"text": "明天大手町10点前到，电车太吵我受不了",
                                  "user": "t-conv"}).json()
    check("first turn plans", d.get("ok"), str(d.get("message")))
    check("first turn returns context", bool(d.get("context")))
    check("replies in Chinese", d["options"][0]["tag"] == "最安静",
          d["options"][0]["tag"])
    first_depart = d["options"][0]["depart"]

    d2 = c.post("/api/plan", json={"text": "早半小时出发", "user": "t-conv",
                                   "context": d["context"]}).json()
    check("follow-up understood", d2.get("mode") == "refine", str(d2.get("mode")))
    check("follow-up moves the departure", d2["options"][0]["depart"] != first_depart,
          "%s -> %s" % (first_depart, d2["options"][0]["depart"]))
    check("follow-up replies in Chinese",
          bool(d2.get("reply")) and any("一" <= ch <= "鿿" for ch in d2["reply"]),
          str(d2.get("reply")))

    d3 = c.post("/api/plan", json={"text": "太吵了，再安静一点", "user": "t-conv",
                                   "context": d2["context"]}).json()
    check("time budget rose after 'too loud'",
          d3["profile_used"]["lambda_minutes"] > d2["profile_used"]["lambda_minutes"],
          "%s -> %s" % (d2["profile_used"]["lambda_minutes"],
                        d3["profile_used"]["lambda_minutes"]))
    check("earlier departure is still honoured",
          d3["options"][0]["depart"] == d2["options"][0]["depart"],
          "%s vs %s" % (d2["options"][0]["depart"], d3["options"][0]["depart"]))

    d4 = c.post("/api/plan", json={"text": "有没有不用换乘的", "user": "t-conv",
                                   "context": d3["context"]}).json()
    check("constraints accumulate",
          (d4.get("constraints_applied") or {}).get("max_transfers") == 0
          and "depart_not_after" in (d4.get("constraints_applied") or {}),
          str(d4.get("constraints_applied")))
    check("noise weight persists",
          d4["profile_used"]["noise"] >= d3["profile_used"]["noise"],
          "%s -> %s" % (d3["profile_used"]["noise"], d4["profile_used"]["noise"]))

    # an unparsable message mid-conversation must not error
    d5 = c.post("/api/plan", json={"text": "嗯嗯", "user": "t-conv",
                                   "context": d4["context"]}).json()
    check("unparsable follow-up still answers", d5.get("ok"), str(d5.get("message")))

    # with no context at all, we do ask where they are going
    d6 = c.post("/api/plan", json={"text": "嗯嗯", "user": "t-conv2"})
    check("no destination and no context asks for one", d6.status_code == 400,
          str(d6.status_code))


def test_delays():
    print("delay layer")
    from app import delays
    risk = {"odpt.Railway:TokyoMetro.Yurakucho": 0.8}
    spread = delays.apply_diversion(risk, NET)
    check("disrupted line keeps its risk",
          spread["odpt.Railway:TokyoMetro.Yurakucho"] >= 0.8)
    others = {k: v for k, v in spread.items() if k != "odpt.Railway:TokyoMetro.Yurakucho"}
    check("diversion raises connected lines", any(v > delays.NORMAL_RISK for v in others.values()),
          str(sorted(others.values(), reverse=True)[:3]))
    check("diversion stays below the disrupted line",
          all(v < spread["odpt.Railway:TokyoMetro.Yurakucho"] for v in others.values()))
    check("no disruption means no diversion", delays.apply_diversion({}, NET) == {})
    check("status words map to risk",
          delays.status_to_risk("運転見合わせ") > delays.status_to_risk("列車遅延")
          > delays.status_to_risk("平常運転"))


def test_accuracy_and_data_reading():
    print("model accuracy & data reading")
    # 1. Smooth time_factor without 07:00 drop, peaking around 08:30 not 07:30
    f655 = MODEL.time_factor(datetime(2026, 12, 10, 6, 55), line_id="odpt.Railway:TokyoMetro.Marunouchi")
    f700 = MODEL.time_factor(datetime(2026, 12, 10, 7, 0), line_id="odpt.Railway:TokyoMetro.Marunouchi")
    f730 = MODEL.time_factor(datetime(2026, 12, 10, 7, 30), line_id="odpt.Railway:TokyoMetro.Marunouchi")
    f830 = MODEL.time_factor(datetime(2026, 12, 10, 8, 30), line_id="odpt.Railway:TokyoMetro.Marunouchi")
    check("no 07:00 discontinuity drop", f655 < f700, "%.3f vs %.3f" % (f655, f700))
    check("08:30 peak > 07:30 on Marunouchi", f830 > f730, "%.3f vs %.3f" % (f830, f730))

    # 2. Shinjuku -> Otemachi by 9:00 has a real trade-off (peak is not over at 8:35)
    p = plan("Shinjuku", "Otemachi", datetime(2026, 12, 10, 9, 0), Profile())
    check("Shinjuku->Otemachi by 9:00 has trade-off", not p.get("no_tradeoff"), str(p.get("lead")))

    # 3. Directional crowding: morning inbound > outbound; evening outbound > inbound
    m_in = MODEL.crowding("odpt.Railway:TokyoMetro.Tozai", 0.8, datetime(2026, 12, 10, 8, 15), toward_cbd=1.0)
    m_out = MODEL.crowding("odpt.Railway:TokyoMetro.Tozai", 0.8, datetime(2026, 12, 10, 8, 15), toward_cbd=-1.0)
    check("morning inbound Tozai > outbound", m_in > m_out + 0.15, "%.3f vs %.3f" % (m_in, m_out))
    e_in = MODEL.crowding("odpt.Railway:TokyoMetro.Tozai", 0.8, datetime(2026, 12, 10, 18, 15), toward_cbd=1.0)
    e_out = MODEL.crowding("odpt.Railway:TokyoMetro.Tozai", 0.8, datetime(2026, 12, 10, 18, 15), toward_cbd=-1.0)
    check("evening outbound Tozai > inbound", e_out > e_in, "%.3f vs %.3f" % (e_out, e_in))

    # 4. Both-ends terminus boarding detection
    it_nf = NET.routes("Nishi-funabashi", "Otemachi", max_routes=1)[0]
    check("Nishi-funabashi (index=23) recognised as terminus", it_nf.legs[0].from_is_terminus)

    # 5. Missing line fallbacks
    check("Arakawa < NipporiToneri peak rate",
          MODEL.peak_rate("odpt.Railway:Toei.Arakawa") < MODEL.peak_rate("odpt.Railway:Toei.NipporiToneri"))
    check("MarunouchiBranch < Marunouchi peak rate",
          MODEL.peak_rate("odpt.Railway:TokyoMetro.MarunouchiBranch") < MODEL.peak_rate("odpt.Railway:TokyoMetro.Marunouchi"))

    # 6. ODPT departure_times & build_network calibration preservation
    from app.odpt import OdptClient
    cli = OdptClient(key="dummy")
    cli.station_timetable = lambda r, s, calendar="": [{
        "odpt:stationTimetableObject": [
            {"odpt:departureTime": "07:52"},
            {"odpt:departureTime": "08:04"},
            {"odpt:departureTime": "09:10"},
        ]
    }]
    deps = cli.departure_times("odpt.Railway:TokyoMetro.Tozai", "odpt.Station:TokyoMetro.Tozai.NishiFunabashi",
                               datetime(2026, 12, 10, 7, 50), datetime(2026, 12, 10, 8, 50))
    check("ODPT departure_times filters and sorts",
          [d.strftime("%H:%M") for d in deps] == ["07:52", "08:04"], str(deps))

    # 7. Directional trainer fits inbound/outbound multipliers & /api/model/train works
    from fastapi.testclient import TestClient
    from app.main import app as fastapi_app
    c = TestClient(fastapi_app)
    tr = c.post("/api/model/train").json()
    check("/api/model/train succeeds", tr.get("ok"), str(tr))
    mults = tr.get("directional_multipliers") or {}
    check("trainer learns Tozai inbound > outbound",
          mults.get("odpt.Railway:TokyoMetro.Tozai|inbound|morning_peak", 0)
          > mults.get("odpt.Railway:TokyoMetro.Tozai|outbound|morning_peak", 1),
          str(mults))


if __name__ == "__main__":
    for fn in (test_network, test_routes, test_congestion, test_scoring,
               test_plan, test_parser, test_i18n, test_conversation,
               test_api_conversation, test_delays,
               test_accuracy_and_data_reading):
        fn()
    print()
    if FAILS:
        print("%d FAILED: %s" % (len(FAILS), ", ".join(FAILS)))
        sys.exit(1)
    print("all checks passed")
