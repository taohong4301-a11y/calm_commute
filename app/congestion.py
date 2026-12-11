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
from typing import Dict, Optional, Tuple

from . import config

# Per-line noise coefficient, 0..1. PLACEHOLDER weights reflecting tunnel
# profile, curve squeal and rolling stock; the brief's plan is to replace these
# with crowdsourced dB readings (level only, no audio recorded).
LINE_NOISE = {
    "odpt.Railway:TokyoMetro.Ginza": 0.68,           # oldest shallow tunnel, sharp curves
    "odpt.Railway:TokyoMetro.Marunouchi": 0.70,      # tight bore, sharp curves, high-pitched
    "odpt.Railway:TokyoMetro.MarunouchiBranch": 0.58,
    "odpt.Railway:TokyoMetro.Hibiya": 0.62,
    "odpt.Railway:TokyoMetro.Tozai": 0.75,           # long fast above-ground stretches
    "odpt.Railway:TokyoMetro.Chiyoda": 0.60,
    "odpt.Railway:TokyoMetro.Yurakucho": 0.55,
    "odpt.Railway:TokyoMetro.Hanzomon": 0.50,        # newer, deeper, quieter
    "odpt.Railway:TokyoMetro.Namboku": 0.45,         # full-height platform doors, quieter
    "odpt.Railway:TokyoMetro.Fukutoshin": 0.48,      # newer rolling stock + platform doors
    "odpt.Railway:Toei.Asakusa": 0.62,
    "odpt.Railway:Toei.Mita": 0.55,
    "odpt.Railway:Toei.Shinjuku": 0.60,
    "odpt.Railway:Toei.Oedo": 0.72,                  # linear motor, small tunnel, rail squeal
    "odpt.Railway:Toei.NipporiToneri": 0.52,
    "odpt.Railway:Toei.Arakawa": 0.50,
    "odpt.Railway:JR-East.ChuoRapid": 0.65,
}
DEFAULT_NOISE = 0.6

# Baseline delay risk, 0..1. Driven mainly by through-running: a line that
# accepts trains from other operators inherits their disruptions.
# Replaced by live odpt:TrainInformation when ODPT_KEY is set.
LINE_DELAY_RISK = {
    "odpt.Railway:TokyoMetro.Ginza": 0.08,           # self-contained, no through service
    "odpt.Railway:TokyoMetro.Marunouchi": 0.08,      # self-contained, no through service
    "odpt.Railway:TokyoMetro.MarunouchiBranch": 0.07,
    "odpt.Railway:TokyoMetro.Hibiya": 0.16,          # through to Tobu Skytree
    "odpt.Railway:TokyoMetro.Tozai": 0.22,           # through to JR Chuo-Sobu and Toyo Rapid
    "odpt.Railway:TokyoMetro.Chiyoda": 0.20,         # through to Odakyu and JR Joban
    "odpt.Railway:TokyoMetro.Yurakucho": 0.18,       # through to Tobu and Seibu
    "odpt.Railway:TokyoMetro.Hanzomon": 0.20,        # through to Tobu and Tokyu
    "odpt.Railway:TokyoMetro.Namboku": 0.16,         # through to Tokyu Meguro and Saitama
    "odpt.Railway:TokyoMetro.Fukutoshin": 0.22,      # 5-way through-running (Tobu/Seibu/Tokyu/Minatomirai)
    "odpt.Railway:Toei.Asakusa": 0.20,               # through to Keikyu and Keisei
    "odpt.Railway:Toei.Mita": 0.12,                  # through to Tokyu Meguro
    "odpt.Railway:Toei.Shinjuku": 0.15,              # through to Keio
    "odpt.Railway:Toei.Oedo": 0.08,                  # self-contained loop, no through service
    "odpt.Railway:Toei.NipporiToneri": 0.10,
    "odpt.Railway:Toei.Arakawa": 0.12,
    "odpt.Railway:JR-East.ChuoRapid": 0.25,
}
DEFAULT_DELAY_RISK = 0.15

# Modelled headways (minutes) by period, per line family. ODPT station
# timetables replace these entirely when a key is present.
HEADWAY_PEAK = 3
HEADWAY_SHOULDER = 4
HEADWAY_OFFPEAK = 6


# Lines without their own MLIT congestion row; fall back to a sibling (with
# scale factor) or a conservative estimate.
CONGESTION_FALLBACK = {
    "odpt.Railway:TokyoMetro.MarunouchiBranch": ("odpt.Railway:TokyoMetro.Marunouchi", 0.65),
    "odpt.Railway:Toei.NipporiToneri": 135.0,
    "odpt.Railway:Toei.Arakawa": 95.0,
}


def _parse_window_center(window: Optional[str]) -> float:
    """Parse '07:50-08:50' -> 8.333 (hours). Defaults to 8.5 (08:00-09:00)."""
    if not window or "-" not in window:
        return 8.5
    try:
        a, b = window.split("-", 1)
        ah, am = (int(x) for x in a.strip().split(":"))
        bh, bm = (int(x) for x in b.strip().split(":"))
        return ((ah + am / 60.0) + (bh + bm / 60.0)) / 2.0
    except Exception:
        return 8.5


class CongestionModel:
    def __init__(self, raw: dict):
        self.raw = raw
        self.lines = raw["lines"]
        self.shape = raw["time_of_day_shape"]
        self.meta = raw.get("_meta", {})
        self.learned: dict = {}
        self.reload_learned()

    def reload_learned(self) -> None:
        from . import trainer
        rates = {lid: self.peak_rate(lid) for lid in self.lines}
        self.learned = trainer.load_learned(rates)

    # ------------------------------------------------------------------ rates
    def _row_for(self, line_id: str) -> Tuple[dict, float]:
        row = self.lines.get(line_id)
        if row:
            return row, 1.0
        fb = CONGESTION_FALLBACK.get(line_id)
        if isinstance(fb, tuple):
            ref_id, scale = fb
            return self.lines.get(ref_id, {}), scale
        return {}, 1.0

    def peak_rate(self, line_id: str) -> float:
        """Surveyed peak congestion rate in percent, newest year available."""
        row, scale = self._row_for(line_id)
        if not row:
            fb = CONGESTION_FALLBACK.get(line_id)
            if isinstance(fb, (int, float)):
                return float(fb)
            return 140.0
        for key in ("fy2025", "fy2024", "fy2019"):
            v = row.get(key)
            if v:
                return float(v) * scale
        return 140.0

    def secondary_rate(self, line_id: str) -> Optional[float]:
        """Reverse-direction or secondary-section surveyed rate, if available."""
        row, scale = self._row_for(line_id)
        sec = row.get("secondary_section") if row else None
        if not sec:
            return None
        for key in ("fy2025", "fy2024", "fy2019"):
            v = sec.get(key)
            if v:
                return float(v) * scale
        return None

    def rate_source(self, line_id: str) -> dict:
        row, _ = self._row_for(line_id)
        year = next((k for k in ("fy2025", "fy2024", "fy2019") if row.get(k)), None)
        return {
            "percent": round(self.peak_rate(line_id), 1),
            "fiscal_year": year,
            "section": row.get("section"),
            "survey_window": row.get("window"),
            "source": "MLIT 都市鉄道の混雑率調査結果",
        }

    def time_factor(self, when: datetime, weekend: bool = False,
                    line_id: Optional[str] = None) -> float:
        """Smoothly interpolated between hourly midpoints (h:30).

        Each hourly anchor in congestion_rates.json represents that hour's
        average (centered at h + 0.5). Anchoring at h:30 and adding a smooth
        Gaussian peak around each line's surveyed window avoids artificial
        jumps at 07:00/10:00 and keeps 08:20-08:40 as the true morning peak.
        """
        table = self.shape["weekend" if weekend else "weekday"]

        def at(h: int) -> float:
            return float(table.get(str(h % 24), 0.5))

        t_hours = when.hour + when.minute / 60.0
        # Shift by -0.5 so that h + 0.5 maps to integer h
        shifted = t_hours - 0.5
        h0 = int(math.floor(shifted))
        frac = shifted - h0
        f = at(h0) * (1.0 - frac) + at(h0 + 1) * frac

        if not weekend:
            row, _ = self._row_for(line_id) if line_id else ({}, 1.0)
            peak_center = _parse_window_center(row.get("window"))
            # Smooth bell around the line's surveyed peak window (peaks at 1.00)
            f *= 0.94 + 0.06 * math.exp(-((t_hours - peak_center) / 0.45) ** 2)
        return f

    # --------------------------------------------------------------- crowding
    def _direction_rate(self, line_id: str, when: datetime, weekend: bool,
                        toward_cbd: float) -> float:
        """Adjust peak rate for travel direction (inbound vs outbound) using trained calibration."""
        peak = self.peak_rate(line_id)
        if weekend or abs(toward_cbd) < 0.05:
            return peak
        from . import trainer
        period = trainer.period_for(when)
        dkey = trainer.direction_key(toward_cbd)
        mults = self.learned.get("directional_multipliers", {})
        learned_key = "%s|%s|%s" % (line_id, dkey, period)
        if learned_key in mults:
            blend = min(1.0, abs(toward_cbd))
            return peak * (1.0 - blend * (1.0 - float(mults[learned_key])))

        t_hours = when.hour + when.minute / 60.0
        sec = self.secondary_rate(line_id)
        reverse_ratio = (sec / peak) if (sec and peak > 0) else 0.68
        reverse_ratio = max(0.55, min(0.95, reverse_ratio))

        def _window_weight(t: float, start: float, end: float, ramp: float = 0.5) -> float:
            if t <= start or t >= end:
                return 0.0
            if t < start + ramp:
                return (t - start) / ramp
            if t > end - ramp:
                return (end - t) / ramp
            return 1.0

        # Smoothly ramp directional asymmetry into/out of morning and evening rush
        m_w = _window_weight(t_hours, 6.25, 10.25, ramp=0.5)
        e_w = _window_weight(t_hours, 16.5, 21.5, ramp=0.5)

        if m_w > 0 and toward_cbd < 0:
            blend = min(1.0, -toward_cbd) * m_w
            return peak * (1.0 - blend * (1.0 - reverse_ratio))
        if e_w > 0 and toward_cbd > 0:
            blend = min(1.0, toward_cbd) * e_w
            return peak * (1.0 - blend * (1.0 - max(0.70, reverse_ratio)))
        return peak

    def crowding(self, line_id: str, centrality: float, when: datetime,
                 weekend: bool = False, toward_cbd: float = 0.0,
                 bottleneck: float = 0.0) -> float:
        """Segment crowding as 0..1.

        0.0  empty car, sit anywhere
        0.45 ~100% of nominal capacity: seats full, light standing
        0.70 ~150%: shoulder to shoulder, the government's stated target ceiling
        1.00 ~220%: crush
        """
        base_rate = self._direction_rate(line_id, when, weekend, toward_cbd)
        rate = base_rate * self.time_factor(when, weekend, line_id=line_id)
        # Spatial scale: either near the CBD or overlapping the line's MLIT
        # surveyed bottleneck section (e.g. Nishi-funabashi -> Monzen-nakacho).
        cbd_scale = 0.55 + 0.45 * max(0.0, min(1.0, centrality))
        bn_scale = 0.65 + 0.35 * max(0.0, min(1.0, bottleneck))
        rate *= max(cbd_scale, bn_scale if bottleneck > 0 else 0.0)
        return max(0.0, min(1.0, (rate - 30.0) / 190.0))

    @staticmethod
    def car_factor(car: int, cars: int) -> float:
        """Cars near the middle sit by the stairs and fill first; ends are calmer."""
        if cars <= 1:
            return 1.0
        p = (car - 1) / float(cars - 1)
        return 0.82 + 0.34 * math.sin(math.pi * p)

    def car_crowding(self, line_id: str, centrality: float, when: datetime,
                     car: int, cars: int, weekend: bool = False,
                     toward_cbd: float = 0.0, bottleneck: float = 0.0) -> float:
        base = self.crowding(line_id, centrality, when, weekend,
                             toward_cbd=toward_cbd, bottleneck=bottleneck)
        return max(0.0, min(1.0, base * self.car_factor(car, cars)))

    @staticmethod
    def seat_chance(car_crowding: float, boarding_at_terminus: bool = False) -> float:
        s = 1.12 - 1.45 * car_crowding
        if boarding_at_terminus:
            s += 0.22
        return max(0.02, min(0.97, s))

    def noise(self, line_id: str, car_crowding: float) -> float:
        base = LINE_NOISE.get(line_id, DEFAULT_NOISE)
        bias = float(self.learned.get("noise_bias", {}).get(line_id, 0.0))
        return max(0.0, min(1.0, 0.55 * car_crowding + 0.45 * (base + bias)))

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
