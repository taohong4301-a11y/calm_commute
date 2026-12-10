# -*- coding: utf-8 -*-
"""Builds data/network.json: the full Tokyo Metro + Toei subway network.

Source
------
Static network data (station order, titles, coordinates, car counts, line
colours, interchange groupings) comes from nagix/mini-tokyo-3d, which is MIT
licensed and itself derives the data from the Public Transportation Open Data
Center (ODPT). Attribution for both is carried in network.json["_meta"] and
rendered in the app footer.

    https://github.com/nagix/mini-tokyo-3d   (MIT)
    https://www.odpt.org/                    (ODPT)

Usage
-----
    python data/_build_network.py            # build from data/vendor/*.json
    python data/_build_network.py --fetch    # re-download upstream first

What is derived rather than copied
----------------------------------
* hop times      - from great-circle distance between consecutive stations,
                   calibrated against published end-to-end journey times.
* transfer times - from the real walking distance between the two platforms'
                   coordinates, plus a fixed overhead, with hand overrides for
                   interchanges known to be unusually long or loud.
* corridor load  - modelled from walk distance and how central the station is.

Line ids are emitted in ODPT form (odpt.Railway:TokyoMetro.Marunouchi) so the
same congestion table and the live ODPT client both line up without mapping.
"""
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "vendor")
UPSTREAM = "https://raw.githubusercontent.com/nagix/mini-tokyo-3d/master/data"
FILES = ["railways.json", "stations.json", "station-groups.json"]

OPERATORS = ("TokyoMetro.", "Toei.")

# Walking speed through a station complex, including stairs and ticket gates.
WALK_KMH = 3.6
# Minimum change time even when two platforms are nearly on top of each other.
MIN_TRANSFER_MIN = 2
# Added to every cross-sub-group change: gates, stairs, finding the platform.
TRANSFER_OVERHEAD_MIN = 1

# Calibration targets: published typical journey times (minutes) used to fit
# the average operating speed. Chosen on lines with different characteristics.
CALIBRATION = [
    ("TokyoMetro.Marunouchi", "Shinjuku", "Otemachi", 19),
    ("TokyoMetro.Tozai", "NishiFunabashi", "Otemachi", 33),
    ("TokyoMetro.Ginza", "Shibuya", "Asakusa", 32),
    ("Toei.Oedo", "Shinjuku", "Daimon", 20),
]

# Interchanges where the walk alone understates the experience: long tunnels,
# loud concourses. (station_en, lineA_suffix, lineB_suffix) -> (extra_min, load, note)
HARD_INTERCHANGES = {
    ("Otemachi", "Toei.Mita", "TokyoMetro.Marunouchi"):
        (3, 0.75, "Long underground corridor across the Otemachi concourse"),
    ("Otemachi", "Toei.Mita", "TokyoMetro.Tozai"):
        (2, 0.70, "Long corridor"),
    ("Shinjuku", "TokyoMetro.Marunouchi", "Toei.Shinjuku"):
        (2, 0.85, "Crosses the Shinjuku central concourse: very busy and loud 08:00-09:30"),
    ("Shinjuku", "TokyoMetro.Marunouchi", "Toei.Oedo"):
        (2, 0.80, "Busy concourse"),
    ("Iidabashi", "TokyoMetro.Tozai", "TokyoMetro.Yurakucho"):
        (2, 0.55, "Long passage"),
    ("Nagatacho", "TokyoMetro.Yurakucho", "TokyoMetro.Hanzomon"):
        (1, 0.45, "Deep level change"),
    ("Kokkaigijidomae", "TokyoMetro.Marunouchi", "TokyoMetro.Chiyoda"):
        (2, 0.50, "Deep interchange with long escalators"),
    ("Oshiage", "Toei.Asakusa", "TokyoMetro.Hanzomon"):
        (1, 0.55, ""),
}

# Lines without their own MLIT congestion row; fall back to a sibling or a
# conservative default. Recorded so the app can say so.
CONGESTION_FALLBACK = {
    "odpt.Railway:TokyoMetro.MarunouchiBranch": "odpt.Railway:TokyoMetro.Marunouchi",
    "odpt.Railway:Toei.NipporiToneri": None,
    "odpt.Railway:Toei.Arakawa": None,
}


def fetch():
    import urllib.request
    os.makedirs(VENDOR, exist_ok=True)
    for f in FILES:
        url = "%s/%s" % (UPSTREAM, f)
        sys.stdout.write("fetching %s ... " % f)
        sys.stdout.flush()
        with urllib.request.urlopen(url, timeout=120) as r:
            raw = json.loads(r.read().decode("utf-8"))
        # keep only what we need, so the vendored copy stays small
        if f == "railways.json":
            raw = [x for x in raw if x.get("id", "").startswith(OPERATORS)]
        elif f == "stations.json":
            raw = [x for x in raw if x.get("id", "").startswith(OPERATORS)]
            for x in raw:
                x.pop("exit", None)
                x.pop("altitude", None)
        with io.open(os.path.join(VENDOR, f), "w", encoding="utf-8") as fh:
            json.dump(raw, fh, ensure_ascii=False)
        print("%d records" % len(raw))


def load(f):
    p = os.path.join(VENDOR, f)
    if not os.path.exists(p):
        raise SystemExit("missing %s -- run: python data/_build_network.py --fetch" % p)
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def haversine_km(a, b):
    """a, b are [lon, lat]."""
    lon1, lat1, lon2, lat2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    dlon, dlat = lon2 - lon1, lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def odpt_id(short):
    return "odpt.Railway:" + short


def licence_for(short):
    # Audited against https://ckan.odpt.org on 2026-12-10.
    if short.startswith("TokyoMetro."):
        return "basic"     # 公共交通オープンデータ基本ライセンス
    if short.startswith("Toei."):
        return "ccby"      # CC BY 4.0
    return "unknown"


def main():
    if "--fetch" in sys.argv:
        fetch()

    railways = [r for r in load("railways.json") if r.get("id", "").startswith(OPERATORS)]
    stations = {s["id"]: s for s in load("stations.json") if s.get("id", "").startswith(OPERATORS)}
    groups = load("station-groups.json")

    # ---------------------------------------------------------------- lines
    lines = {}
    for r in railways:
        short = r["id"]
        order = r.get("stations") or []
        if len(order) < 2:
            continue
        sts = []
        for i, sid in enumerate(order):
            s = stations.get(sid)
            if not s:
                continue
            title = s.get("title") or {}
            sts.append({
                "index": i + 1,
                "code": "%s%02d" % (short.split(".")[-1][:2].upper(), i + 1),
                "name_en": title.get("en") or sid.split(".")[-1],
                "name_ja": title.get("ja") or "",
                "name_zh": title.get("zh-Hans") or "",
                "coord": s.get("coord"),
                "odpt_station": "odpt.Station:" + sid,
                "sid": sid,
            })
        if len(sts) < 2:
            continue
        t = r.get("title") or {}
        lines[odpt_id(short)] = {
            "id": odpt_id(short),
            "short_id": short,
            "name_en": (t.get("en") or short.split(".")[-1]).replace(" Line", ""),
            "name_ja": t.get("ja") or "",
            "name_zh": t.get("zh-Hans") or "",
            "code": r.get("lineCode") or "",
            "colour": r.get("color") or "#2F6F6A",
            "cars": r.get("carComposition") or 8,
            "licence": licence_for(short),
            "stations": sts,
        }

    # ------------------------------------------------------- calibrate speed
    def seg_km(line, a_en, b_en):
        sts = lines[odpt_id(line)]["stations"]
        ia = ib = None
        for s in sts:
            key = s["sid"].split(".")[-1]
            if key == a_en:
                ia = s["index"]
            if key == b_en:
                ib = s["index"]
        if ia is None or ib is None:
            return None, None
        lo, hi = min(ia, ib), max(ia, ib)
        km = sum(haversine_km(sts[i - 1]["coord"], sts[i]["coord"])
                 for i in range(lo, hi))
        return km, hi - lo

    speeds = []
    for line, a, b, mins in CALIBRATION:
        if odpt_id(line) not in lines:
            continue
        km, stops = seg_km(line, a, b)
        if not km:
            continue
        speeds.append((line, km, stops, mins, km / (mins / 60.0)))
    if speeds:
        avg_speed = sum(s[4] for s in speeds) / len(speeds)
    else:
        avg_speed = 27.0
    print("speed calibration (km/h, including stops):")
    for line, km, stops, mins, sp in speeds:
        print("   %-26s %5.1f km / %2d stops / %2d min -> %4.1f km/h" % (line, km, stops, mins, sp))
    print("   average (fallback): %.2f km/h" % avg_speed)

    # Per-line operating speed. A single average would claim the Tozai Line
    # (long fast above-ground stretches) and the Oedo Line (deep, tight curves)
    # run at the same speed, which they plainly do not.
    line_speed = {odpt_id(l): sp for l, _km, _st, _m, sp in speeds}
    speed_source = {lid: "calibrated" for lid in line_speed}
    # A street tram is not a subway; this one is widely documented as slow.
    SLOW = {"odpt.Railway:Toei.Arakawa": 13.5,
            "odpt.Railway:Toei.NipporiToneri": 22.0}
    for lid, sp in SLOW.items():
        if lid in lines:
            line_speed[lid] = sp
            speed_source[lid] = "known-slow mode (tram / people mover)"
    for lid in lines:
        if lid not in line_speed:
            line_speed[lid] = avg_speed
            speed_source[lid] = "fallback average of calibrated lines"

    # ------------------------------------------------------------ hop times
    for lid, ln in lines.items():
        sts = ln["stations"]
        sp = line_speed[lid]
        hops = []
        for i in range(1, len(sts)):
            a, b = sts[i - 1].get("coord"), sts[i].get("coord")
            if not a or not b:
                hops.append(110)
                continue
            km = haversine_km(a, b)
            secs = int(round(km / sp * 3600.0))
            hops.append(max(55, min(400, secs)))
        ln["hop_seconds_list"] = hops
        ln["hop_seconds"] = int(round(sum(hops) / len(hops))) if hops else 110
        ln["speed_kmh"] = round(sp, 1)
        ln["speed_source"] = speed_source[lid]
        ln["length_km"] = round(sum(
            haversine_km(sts[i - 1]["coord"], sts[i]["coord"])
            for i in range(1, len(sts))
            if sts[i - 1].get("coord") and sts[i].get("coord")), 2)

    # ----------------------------------------------------------- transfers
    sid_to_node = {}
    for lid, ln in lines.items():
        for s in ln["stations"]:
            sid_to_node[s["sid"]] = (lid, s["index"], s)

    transfers = []
    seen_pairs = set()
    for group in groups:
        # group = list of sub-groups; sub-group = station ids sharing a platform area
        subs = [[sid for sid in sub if sid in sid_to_node] for sub in group]
        subs = [s for s in subs if s]
        if not subs:
            continue
        flat = [(gi, sid) for gi, sub in enumerate(subs) for sid in sub]
        for i in range(len(flat)):
            for j in range(i + 1, len(flat)):
                (gi, sa), (gj, sb) = flat[i], flat[j]
                la, ia, oa = sid_to_node[sa]
                lb, ib, ob = sid_to_node[sb]
                if la == lb:
                    continue
                key = tuple(sorted([sa, sb]))
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)

                if oa.get("coord") and ob.get("coord"):
                    walk_km = haversine_km(oa["coord"], ob["coord"])
                else:
                    walk_km = 0.15
                mins = walk_km / WALK_KMH * 60.0
                if gi != gj:
                    mins += TRANSFER_OVERHEAD_MIN
                mins = max(MIN_TRANSFER_MIN, mins)

                note = ""
                corridor_load = min(0.85, 0.28 + walk_km * 2.2)
                hit = (HARD_INTERCHANGES.get((oa["name_en"], la.split(":")[-1], lb.split(":")[-1]))
                       or HARD_INTERCHANGES.get((oa["name_en"], lb.split(":")[-1], la.split(":")[-1])))
                if hit:
                    extra, corridor_load, note = hit
                    mins += extra
                transfers.append({
                    "station_en": oa["name_en"],
                    "station_ja": oa["name_ja"],
                    "from_line": la, "to_line": lb,
                    "from_index": ia, "to_index": ib,
                    "minutes": int(round(mins)),
                    "walk_km": round(walk_km, 3),
                    "corridor_load": round(corridor_load, 2),
                    "same_platform_area": gi == gj,
                    "note": note,
                })

    # ----------------------------------------------------------------- out
    net = {
        "_meta": {
            "what": "Full Tokyo Metro + Toei subway network.",
            "built": "2026-12-10",
            "lines": len(lines),
            "stations": sum(len(l["stations"]) for l in lines.values()),
            "transfers": len(transfers),
            "attribution": (
                "Static network data derived from nagix/mini-tokyo-3d (MIT), which "
                "sources it from the Public Transportation Open Data Center (ODPT). "
                "https://github.com/nagix/mini-tokyo-3d  https://www.odpt.org/"),
            "station_order_source": "mini-tokyo-3d railways.json (ODPT-derived)",
            "coordinates_source": "mini-tokyo-3d stations.json (ODPT-derived)",
            "interchange_source": "mini-tokyo-3d station-groups.json (ODPT-derived)",
            "hop_times": ("DERIVED: great-circle distance between consecutive stations "
                          "at %.1f km/h average operating speed, calibrated against "
                          "published journey times. Replaced by real "
                          "odpt:StationTimetable times when ODPT_KEY is set." % avg_speed),
            "transfer_times": ("DERIVED: walking distance between the two platforms' "
                               "coordinates at %.1f km/h, plus %d min overhead when the "
                               "platforms are in different areas of the complex, plus "
                               "hand overrides for known long or loud interchanges."
                               % (WALK_KMH, TRANSFER_OVERHEAD_MIN)),
            "calibration": [
                {"line": l, "km": round(km, 2), "stops": st,
                 "published_minutes": m, "implied_kmh": round(sp, 1)}
                for l, km, st, m, sp in speeds
            ],
            "average_speed_kmh": round(avg_speed, 2),
            "congestion_fallback": CONGESTION_FALLBACK,
            "licence_audit": {
                "audited": "2026-12-10 against https://ckan.odpt.org",
                "basic_on_registration": ("All 10 Tokyo Metro datasets (railway, station, "
                                          "station timetable, train timetable, train status/"
                                          "delays, passenger survey, GTFS-RT alerts) are "
                                          "公共交通オープンデータ基本ライセンス."),
                "ccby": ("All Toei (東京都交通局) rail datasets are CC BY 4.0, including "
                         "列車ロケーション情報 (live train positions)."),
                "challenge_only": ("JR East, Keio and Tobu realtime feeds are 公共交通オープン"
                                   "データチャレンジ限定ライセンス and need a separate Open Data "
                                   "Challenge token. Not required by this app."),
                "conclusion": ("Tokyo Metro + Toei cover the full Calm Commute feature set "
                               "at the lowest permission tier."),
            },
        },
        "lines": lines,
        "transfers": transfers,
    }

    out = os.path.join(HERE, "network.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(net, fh, ensure_ascii=False, separators=(",", ":"))

    print()
    print("lines    : %d" % len(lines))
    print("stations : %d" % net["_meta"]["stations"])
    print("transfers: %d" % len(transfers))
    print("written  : %s (%.0f KB)" % (out, os.path.getsize(out) / 1024.0))


if __name__ == "__main__":
    main()
