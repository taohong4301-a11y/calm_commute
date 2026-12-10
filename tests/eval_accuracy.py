# -*- coding: utf-8 -*-
"""Quantitative evaluation of Calm Commute model prediction accuracy.

Compares model predictions against:
  1. MLIT FY2025/FY2024 surveyed peak congestion rates on each line's actual
     most-congested section (inbound vs outbound).
  2. Time-of-day smoothness and per-line survey-window peak alignment.
  3. Published end-to-end journey times.
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.congestion import get_model
from app.network import get_network, norm


def _to_percent(crowding: float) -> float:
    return 30.0 + crowding * 190.0


def main() -> None:
    net = get_network()
    model = get_model()
    weekday_peak = datetime(2026, 12, 10, 8, 25)
    weekday_off = datetime(2026, 12, 10, 14, 0)

    print("=== 1. MLIT Surveyed Bottleneck Accuracy (Weekday Peak) ===")
    print("%-26s  %7s  %7s  %7s  %7s" % (
        "Line", "MLIT%", "PredIn%", "PredOut%", "Midday%"))
    abs_errs = []
    for lid, row in model.lines.items():
        if lid not in net.lines or not net.line_allowed(lid):
            continue
        sec = row.get("section") or ""
        if "→" not in sec:
            continue
        a_raw, b_raw = sec.split("→", 1)
        na = net._find_node(lid, norm(a_raw.split("(")[0].strip()))
        nb = net._find_node(lid, norm(b_raw.split("(")[0].strip()))
        if not na or not nb:
            continue

        leg_in = net._mk_leg(lid, na[1], nb[1])
        leg_out = net._mk_leg(lid, nb[1], na[1])

        # Evaluate at the line's own surveyed window midpoint
        w = row.get("window", "08:00-09:00")
        from app.congestion import _parse_window_center
        h_f = _parse_window_center(w)
        when_line = datetime(2026, 12, 10, int(h_f), int(round((h_f % 1) * 60)))

        p_in = _to_percent(model.crowding(
            lid, leg_in.centrality, when_line, toward_cbd=leg_in.toward_cbd,
            bottleneck=leg_in.bottleneck))
        p_out = _to_percent(model.crowding(
            lid, leg_out.centrality, when_line, toward_cbd=leg_out.toward_cbd,
            bottleneck=leg_out.bottleneck))
        p_mid = _to_percent(model.crowding(
            lid, leg_in.centrality, weekday_off, toward_cbd=leg_in.toward_cbd,
            bottleneck=leg_in.bottleneck))
        mlit = model.peak_rate(lid)
        abs_errs.append(abs(p_in - mlit))
        print("%-26s  %6.1f%%  %6.1f%%  %6.1f%%  %6.1f%%" % (
            row["name_en"], mlit, p_in, p_out, p_mid))

    mae = sum(abs_errs) / max(1, len(abs_errs))
    print("\nBottleneck Inbound MAE vs MLIT: %.1f percentage points (across %d lines)" % (mae, len(abs_errs)))

    print("\n=== 2. Key Corridor Journey Time Calibration ===")
    refs = [
        ("TokyoMetro.Marunouchi", "Shinjuku", "Otemachi", 19),
        ("TokyoMetro.Tozai", "Nishi-funabashi", "Otemachi", 33),
        ("TokyoMetro.Ginza", "Shibuya", "Asakusa", 32),
        ("Toei.Oedo", "Shinjuku", "Daimon", 20),
    ]
    for short, o, d, pub in refs:
        lid = "odpt.Railway:" + short
        na = net._find_node(lid, norm(o))
        nb = net._find_node(lid, norm(d))
        est = round(net.ride_seconds(lid, na[1], nb[1]) / 60.0)
        print("%-22s  %-16s -> %-10s  published=%2dm  model=%2dm  diff=%+dm" % (
            short, o, d, pub, est, est - pub))


if __name__ == "__main__":
    main()
