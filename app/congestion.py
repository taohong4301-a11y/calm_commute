# -*- coding: utf-8 -*-
"""Crowding, seat chance, noise proxy and delay risk.

There is no public live occupancy feed for Tokyo rail (ODPT's Tokyo Metro
GTFS-RT feed carries service alerts only; Toei publishes train locations but
not occupancy; Google's transit crowdedness is proprietary). So crowding is
MODELLED from the MLIT congestion survey, shaped by time of day and by how
central the segment is, and corrected later by user ratings.

Everything here returns 0..1 "load" numbers. None of them are measurements.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from typing import Dict, Optional

from . import config

# Per-line noise coefficient, 0..1. PLACEHOLDER weights reflecting tunnel
# profile, curve squeal and rolling stock; the brief's plan is to replace these
# with crowdsourced dB readings (level only, no audio recorded).
LINE_NOISE = {
    "odpt.Railway:TokyoMetro.Marunouchi": 0.70,   # tight bore, sharp curves, high-pitched
    "odpt.Railway:TokyoMetro.Tozai": 0.75,        # long fast above-ground stretches
    "odpt.Railway:TokyoMetro.Chiyoda": 0.60,
    "odpt.Railway:TokyoMetro.Hanzomon": 0.50,     # newer, deeper, quieter
    "odpt.Railway:TokyoMetro.Yurakucho": 0.55,
    "odpt.Railway:Toei.Shinjuku": 0.60,
    "odpt.Railway:Toei.Mita": 0.55,
    "odpt.Railway:JR-East.ChuoRapid": 0.65,
}
DEFAULT_NOISE = 0.6

# Baseline delay risk, 0..1. Driven mainly by through-running: a line that
# accepts trains from other operators inherits their disruptions.
# Replaced by live odpt:TrainInformation when ODPT_KEY is set.
LINE_DELAY_RISK = {
    "odpt.Railway:TokyoMetro.Marunouchi": 0.08,   # self-contained, no through service
    "odpt.Railway:TokyoMetro.Tozai": 0.22,        # through to JR Chuo-Sobu and Toyo Rapid
    "odpt.Railway:TokyoMetro.Chiyoda": 0.20,      # through to Odakyu and JR Joban
    "odpt.Railway:TokyoMetro.Hanzomon": 0.20,     # through to Tobu and Tokyu
    "odpt.Railway:TokyoMetro.Yurakucho": 0.18,    # through to Tobu and Seibu
    "odpt.Railway:Toei.Shinjuku": 0.15,           # through to Keio
    "odpt.Railway:Toei.Mita": 0.12,               # through to Tokyu Meguro
    "odpt.Railway:JR-East.ChuoRapid": 0.25,
}
DEFAULT_DELAY_RISK = 0.15

# Modelled headways (minutes) by period, per line family. ODPT station
# timetables replace these entirely when a key is present.
HEADWAY_PEAK = 3
HEADWAY_SHOULDER = 4
HEADWAY_OFFPEAK = 6


class CongestionModel:
    def __init__(self, raw: dict):
        self.raw = raw
        self.lines = raw["lines"]
        self.shape = raw["time_of_day_shape"]
        self.meta = raw.get("_meta", {})

    # ------------------------------------------------------------------ rates
    def peak_rate(self, line_id: str) -> float:
        """Surveyed peak congestion rate in percent, newest year available."""
        row = self.lines.get(line_id)
        if not row:
            return 140.0
        for key in ("fy2025", "fy2024", "fy2019"):
            v = row.get(key)
            if v:
                return float(v)
        return 140.0

    def rate_source(self, line_id: str) -> dict:
        row = self.lines.get(line_id, {})
        year = next((k for k in ("fy2025", "fy2024", "fy2019") if row.get(k)), None)
        return {
            "percent": self.peak_rate(line_id),
            "fiscal_year": year,
            "section": row.get("section"),
            "survey_window": row.get("window"),
            "source": "MLIT 都市鉄道の混雑率調査結果",
        }

    def time_factor(self, when: datetime, weekend: bool = False) -> float:
        """Smoothly interpolated between the hourly anchors.

        A step function would make 06:55 and 07:00 look like different worlds;
        real crowds build continuously, and the departure-time chart is only
        useful if neighbouring slots are comparable.
        """
        table = self.shape["weekend" if weekend else "weekday"]

        def at(h: int) -> float:
            return float(table.get(str(h % 24), 0.5))

        h = when.hour
        frac = when.minute / 60.0
        f = at(h) * (1.0 - frac) + at(h + 1) * frac

        if not weekend and 7 <= h <= 9:
            fine = self.shape["fine_grain_minutes"]["weekday_morning"]
            f *= float(fine[min(when.minute // 5, len(fine) - 1)])
        return f

    # --------------------------------------------------------------- crowding
    def crowding(self, line_id: str, centrality: float, when: datetime,
                 weekend: bool = False) -> float:
        """Segment crowding as 0..1.

        0.0  empty car, sit anywhere
        0.45 ~100% of nominal capacity: seats full, light standing
        0.70 ~150%: shoulder to shoulder, the government's stated target ceiling
        1.00 ~220%: crush
        """
        rate = self.peak_rate(line_id) * self.time_factor(when, weekend)
        # Centrality: the surveyed figure is for the most-congested section, so
        # scale down away from the centre. 0.55..1.0 of the surveyed rate.
        rate *= 0.55 + 0.45 * max(0.0, min(1.0, centrality))
        return max(0.0, min(1.0, (rate - 30.0) / 190.0))

    @staticmethod
    def car_factor(car: int, cars: int) -> float:
        """Cars near the middle sit by the stairs and fill first; ends are calmer."""
        if cars <= 1:
            return 1.0
        p = (car - 1) / float(cars - 1)
        return 0.82 + 0.34 * math.sin(math.pi * p)

    def car_crowding(self, line_id: str, centrality: float, when: datetime,
                     car: int, cars: int, weekend: bool = False) -> float:
        base = self.crowding(line_id, centrality, when, weekend)
        return max(0.0, min(1.0, base * self.car_factor(car, cars)))

    @staticmethod
    def seat_chance(car_crowding: float, boarding_at_terminus: bool = False) -> float:
        s = 1.12 - 1.45 * car_crowding
        if boarding_at_terminus:
            s += 0.22
        return max(0.02, min(0.97, s))

    def noise(self, line_id: str, car_crowding: float) -> float:
        base = LINE_NOISE.get(line_id, DEFAULT_NOISE)
        return max(0.0, min(1.0, 0.55 * car_crowding + 0.45 * base))

    def delay_risk(self, line_id: str, live: Optional[Dict[str, float]] = None) -> float:
        if live and line_id in live:
            return max(0.0, min(1.0, live[line_id]))
        return LINE_DELAY_RISK.get(line_id, DEFAULT_DELAY_RISK)

    @staticmethod
    def headway_minutes(when: datetime, weekend: bool = False) -> int:
        h = when.hour
        if weekend:
            return HEADWAY_SHOULDER if 9 <= h <= 20 else HEADWAY_OFFPEAK
        if 7 <= h <= 9 or 17 <= h <= 19:
            return HEADWAY_PEAK
        if 6 <= h <= 21:
            return HEADWAY_SHOULDER
        return HEADWAY_OFFPEAK


_MODEL: Optional[CongestionModel] = None


def get_model(force_reload: bool = False) -> CongestionModel:
    global _MODEL
    if _MODEL is None or force_reload:
        with open(config.DATA / "congestion_rates.json", encoding="utf-8") as f:
            _MODEL = CongestionModel(json.load(f))
    return _MODEL


def load_band(load: float) -> str:
    """Always paired with a word in the UI -- never colour alone."""
    if load < 0.34:
        return "low"
    if load < 0.62:
        return "medium"
    return "high"
