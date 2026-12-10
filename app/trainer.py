# -*- coding: utf-8 -*-
"""Directional congestion & noise calibration trainer.

Trains per-(line_id, direction, period) multipliers and per-line noise biases
from:
  1. data/directional_observations.json (MLIT primary + reverse-direction records)
  2. cache/feedback.jsonl (crowdsourced after-trip verdicts with route & direction)

Uses regularized shrinkage toward the physical baseline (1.0 for peak direction,
0.68 for reverse direction) so sparse feedback never overfits, while lines with
real directional data or repeated user feedback converge smoothly.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from . import config

OBS_PATH = config.DATA / "directional_observations.json"
FEEDBACK_PATH = config.CACHE / "feedback.jsonl"
LEARNED_PATH = config.CACHE / "learned_calibration.json"

# Regularization strength (in equivalent observations) toward prior ratio
PRIOR_STRENGTH = 1.5
DEFAULT_REVERSE_RATIO = 0.68
DEFAULT_EVENING_INBOUND_RATIO = 0.72


def period_for(when: datetime) -> str:
    h = when.hour + when.minute / 60.0
    if 6.5 <= h <= 10.0:
        return "morning_peak"
    if 17.0 <= h <= 21.0:
        return "evening_peak"
    return "offpeak"


def direction_key(toward_cbd: float) -> str:
    if toward_cbd >= 0.05:
        return "inbound"
    if toward_cbd <= -0.05:
        return "outbound"
    return "neutral"


def _load_observations() -> List[dict]:
    try:
        with open(OBS_PATH, encoding="utf-8") as f:
            return json.load(f).get("observations", [])
    except (OSError, ValueError):
        return []


def _load_feedback() -> List[dict]:
    rows: List[dict] = []
    if not FEEDBACK_PATH.exists():
        return rows
    try:
        with open(FEEDBACK_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return rows


def train(peak_rates: Dict[str, float], save: bool = True) -> dict:
    """Fit directional multipliers and noise biases from observations + feedback."""
    obs = _load_observations()
    fb_rows = _load_feedback()

    # Accumulate weighted ratios: target_rate / line_peak_rate
    # Key: (line_id, direction, period) -> [weighted_sum, total_weight]
    acc: Dict[Tuple[str, str, str], List[float]] = defaultdict(lambda: [0.0, 0.0])

    for row in obs:
        lid = row.get("line_id")
        direction = row.get("direction")
        period = row.get("period", "morning_peak")
        rate = row.get("rate_percent")
        w = float(row.get("weight", 1.0))
        base = peak_rates.get(lid)
        if not lid or not direction or not rate or not base or base <= 0:
            continue
        ratio = max(0.45, min(1.35, float(rate) / float(base)))
        acc[(lid, direction, period)][0] += ratio * w
        acc[(lid, direction, period)][1] += w

    # Incorporate crowdsourced feedback on specific legs/directions
    noise_acc: Dict[str, List[float]] = defaultdict(lambda: [0.0, 0.0])
    fb_used = 0
    for fb in fb_rows:
        verdict = fb.get("verdict")
        opt = fb.get("option")
        if not isinstance(opt, dict):
            continue
        depart_iso = opt.get("depart_iso")
        period = "morning_peak"
        if depart_iso:
            try:
                period = period_for(datetime.fromisoformat(depart_iso))
            except ValueError:
                pass
        for leg in opt.get("legs") or []:
            lid = leg.get("line_id") or leg.get("line")
            if not lid:
                continue
            if not lid.startswith("odpt.Railway:"):
                # Try matching by English name if only short name was stored
                matches = [k for k in peak_rates if k.endswith("." + lid.replace(" ", ""))]
                if not matches:
                    continue
                lid = matches[0]
            dkey = direction_key(float(leg.get("toward_cbd", 0.0)))
            if dkey == "neutral":
                continue
            if verdict == "too_crowded":
                # Nudge crowding ratio upward (+12% over current prior)
                acc[(lid, dkey, period)][0] += 1.12 * 0.35
                acc[(lid, dkey, period)][1] += 0.35
                fb_used += 1
            elif verdict == "fine":
                acc[(lid, dkey, period)][0] += 0.96 * 0.15
                acc[(lid, dkey, period)][1] += 0.15
                fb_used += 1
            elif verdict == "too_loud":
                noise_acc[lid][0] += 0.05 * 0.35
                noise_acc[lid][1] += 0.35
                fb_used += 1

    # Shrinkage toward physical prior
    multipliers: Dict[str, float] = {}
    for (lid, direction, period), (w_sum, w_tot) in acc.items():
        if period == "morning_peak":
            prior = 1.0 if direction == "inbound" else DEFAULT_REVERSE_RATIO
        elif period == "evening_peak":
            prior = 1.0 if direction == "outbound" else DEFAULT_EVENING_INBOUND_RATIO
        else:
            prior = 1.0
        post = (w_sum + PRIOR_STRENGTH * prior) / (w_tot + PRIOR_STRENGTH)
        key = "%s|%s|%s" % (lid, direction, period)
        multipliers[key] = round(max(0.50, min(1.30, post)), 4)

    noise_bias: Dict[str, float] = {}
    for lid, (n_sum, n_tot) in noise_acc.items():
        noise_bias[lid] = round(max(-0.15, min(0.15, n_sum / (n_tot + PRIOR_STRENGTH))), 4)

    artifact = {
        "_meta": {
            "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "observation_count": len(obs),
            "feedback_legs_used": fb_used,
            "prior_strength": PRIOR_STRENGTH,
        },
        "directional_multipliers": multipliers,
        "noise_bias": noise_bias,
    }
    if save:
        try:
            with open(LEARNED_PATH, "w", encoding="utf-8") as f:
                json.dump(artifact, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
    return artifact


def load_learned(peak_rates: Dict[str, float]) -> dict:
    if LEARNED_PATH.exists():
        try:
            with open(LEARNED_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if "directional_multipliers" in data:
                return data
        except (OSError, ValueError):
            pass
    return train(peak_rates, save=True)
