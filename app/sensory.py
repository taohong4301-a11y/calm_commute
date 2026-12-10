# -*- coding: utf-8 -*-
"""Sensory load, the personal profile, and the time-vs-calm trade-off.

    sensory_load = w_crowd  * crowding
                 + w_noise  * noise_proxy
                 + w_xfer   * transfer_complexity
                 + w_uncert * delay_risk            (weights normalised to 1)

    cost = travel_minutes + lambda_user * load_minutes_equivalent

lambda_user is "how many extra minutes of travel I would accept to remove all
sensory load". Everything is per-user and meant to be learned from after-trip
ratings; the defaults below are starting points, not claims about anyone.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .congestion import CongestionModel, load_band
from .network import Itinerary, Leg


@dataclass
class Profile:
    """A person's sensitivities, each 0..1 (0 = untroubled, 1 = very sensitive)."""
    noise: float = 0.8
    crowd: float = 0.65
    seat_need: float = 0.6
    unpredictability: float = 0.5
    # minutes of extra travel the person would trade for removing all load
    lambda_minutes: float = 35.0
    language: str = "en"

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "Profile":
        d = d or {}
        def f(k, default):
            try:
                return max(0.0, min(1.0, float(d.get(k, default))))
            except (TypeError, ValueError):
                return default
        lam = d.get("lambda_minutes", 35.0)
        try:
            lam = max(0.0, min(180.0, float(lam)))
        except (TypeError, ValueError):
            lam = 35.0
        lang = d.get("language") or "en"
        return cls(noise=f("noise", 0.8), crowd=f("crowd", 0.65),
                   seat_need=f("seat_need", 0.6),
                   unpredictability=f("unpredictability", 0.5),
                   lambda_minutes=lam, language=lang)

    def weights(self) -> Dict[str, float]:
        """Normalised component weights. Seat need rides on the crowd term."""
        w_crowd = 0.9 * self.crowd + 0.5 * self.seat_need
        w_noise = 1.15 * self.noise
        w_xfer = 0.45 + 0.5 * self.crowd
        w_uncert = 1.0 * self.unpredictability
        total = w_crowd + w_noise + w_xfer + w_uncert
        if total <= 0:
            return {"crowd": .25, "noise": .25, "xfer": .25, "uncert": .25}
        return {"crowd": w_crowd / total, "noise": w_noise / total,
                "xfer": w_xfer / total, "uncert": w_uncert / total}

    def as_chips(self) -> List[str]:
        """Short human-readable labels, as in the mockup's profile row."""
        def band(v, kind):
            if v >= 0.75:
                return "very sensitive"
            if v >= 0.45:
                return "sensitive"
            return "not sensitive"
        out = ["Noise: %s" % band(self.noise, "noise"),
               "Crowds: %s" % band(self.crowd, "crowd")]
        if self.seat_need >= 0.5:
            out.append("Needs a seat")
        if self.unpredictability >= 0.7:
            out.append("Delays are hard")
        return out


@dataclass
class LegScore:
    leg: Leg
    car: int
    crowding: float
    seat_chance: float
    noise: float
    delay_risk: float


@dataclass
class Scored:
    itinerary: Itinerary
    depart: datetime
    arrive: datetime
    legs: List[LegScore]
    load: float
    components: Dict[str, float]
    cost: float
    deadline: Optional[datetime] = None

    @property
    def minutes(self) -> int:
        """Door-to-door travel time."""
        return int(round((self.arrive - self.depart).total_seconds() / 60.0))

    @property
    def commitment_minutes(self) -> int:
        """How long before the deadline you must set off.

        This, not arrival time, is the axis the person actually trades against
        calm: leaving earlier costs them time, arriving early costs nothing.
        A quicker route lets you leave later, so this rewards speed too.
        """
        if self.deadline is None:
            return self.minutes
        return int(round((self.deadline - self.depart).total_seconds() / 60.0))

    @property
    def band(self) -> str:
        return load_band(self.load)


def transfer_complexity(it: Itinerary, model: Optional[CongestionModel] = None,
                        when: Optional[datetime] = None,
                        weekend: bool = False) -> float:
    """0..1. Counts transfers, their corridor load and their walking length."""
    if not it.transfers:
        return 0.0
    time_scale = 1.0
    if model is not None and when is not None:
        time_scale = 0.40 + 0.60 * min(1.1, model.time_factor(when, weekend))
    acc = 0.0
    for t in it.transfers:
        walk = min(1.0, t.minutes / 9.0)
        acc += 0.45 * walk + 0.55 * min(1.0, t.corridor_load * time_scale)
    # two easy transfers should not score worse than one dreadful one
    per = acc / len(it.transfers)
    count_pen = min(1.0, 0.55 + 0.25 * (len(it.transfers) - 1))
    return max(0.0, min(1.0, per * count_pen + 0.12 * (len(it.transfers) - 1)))


def pick_car(model: CongestionModel, leg: Leg, when: datetime, profile: Profile,
             weekend: bool = False) -> int:
    """Best car for this person: calmest, with a nudge toward a seat."""
    best_car, best_score = 1, 1e9
    for car in range(1, max(1, leg.cars) + 1):
        c = model.car_crowding(leg.line_id, leg.centrality, when, car, leg.cars,
                               weekend, toward_cbd=leg.toward_cbd,
                               bottleneck=leg.bottleneck)
        seat = model.seat_chance(c, boarding_at_terminus=leg.from_is_terminus)
        score = (0.7 + 0.3 * profile.crowd) * c - profile.seat_need * 0.35 * seat
        if score < best_score:
            best_car, best_score = car, score
    return best_car


def score(it: Itinerary, depart: datetime, profile: Profile,
          model: CongestionModel, weekend: bool = False,
          live_delays: Optional[Dict[str, float]] = None,
          deadline: Optional[datetime] = None) -> Scored:
    w = profile.weights()
    t = depart
    leg_scores: List[LegScore] = []
    crowd_acc = noise_acc = delay_acc = 0.0
    weight_acc = 0.0

    for i, leg in enumerate(it.legs):
        car = pick_car(model, leg, t, profile, weekend)
        c = model.car_crowding(leg.line_id, leg.centrality, t, car, leg.cars,
                               weekend, toward_cbd=leg.toward_cbd,
                               bottleneck=leg.bottleneck)
        seat = model.seat_chance(c, boarding_at_terminus=leg.from_is_terminus)
        n = model.noise(leg.line_id, c)
        d = model.delay_risk(leg.line_id, live_delays)
        leg_scores.append(LegScore(leg, car, c, seat, n, d))
        # weight each leg by its duration: a 2-minute hop matters less
        lw = leg.seconds
        crowd_acc += c * lw
        noise_acc += n * lw
        delay_acc += d * lw
        weight_acc += lw
        t = t.replace() + _delta(leg.seconds)
        if i < len(it.transfers):
            t = t + _delta(it.transfers[i].minutes * 60 + 60)

    arrive = t
    if weight_acc <= 0:
        weight_acc = 1.0
    crowd = crowd_acc / weight_acc
    noise = noise_acc / weight_acc
    delay = delay_acc / weight_acc
    xfer = transfer_complexity(it, model=model, when=depart, weekend=weekend)

    # A person who needs a seat and gets none carries load the whole way.
    worst_seat = min([ls.seat_chance for ls in leg_scores] or [1.0])
    seat_penalty = profile.seat_need * (1.0 - worst_seat) * 0.18

    load = (w["crowd"] * crowd + w["noise"] * noise +
            w["xfer"] * xfer + w["uncert"] * delay + seat_penalty)
    load = max(0.0, min(1.0, load))

    if deadline is not None:
        time_cost = (deadline - depart).total_seconds() / 60.0
    else:
        time_cost = (arrive - depart).total_seconds() / 60.0
    cost = time_cost + profile.lambda_minutes * load

    return Scored(itinerary=it, depart=depart, arrive=arrive, legs=leg_scores,
                  load=load, deadline=deadline,
                  components={"crowd": round(crowd, 3), "noise": round(noise, 3),
                              "transfers": round(xfer, 3), "delay_risk": round(delay, 3),
                              "seat_penalty": round(seat_penalty, 3),
                              "weights": {k: round(v, 3) for k, v in w.items()}},
                  cost=cost)


def _delta(seconds: int):
    from datetime import timedelta
    return timedelta(seconds=seconds)


def pareto_front(cands: List[Scored]) -> List[Scored]:
    """Keep only options nothing else beats on BOTH time commitment and load.

    Time commitment = how early you must leave. Dominated means: something else
    lets you leave no earlier AND is no worse for your senses.
    """
    out: List[Scored] = []
    for a in cands:
        dominated = False
        for b in cands:
            if b is a:
                continue
            if (b.commitment_minutes <= a.commitment_minutes and b.load <= a.load and
                    (b.commitment_minutes < a.commitment_minutes or b.load < a.load)):
                dominated = True
                break
        if not dominated:
            out.append(a)
    return out


def choose_three(cands: List[Scored],
                 lambda_minutes: float = 35.0) -> Dict[str, Optional[Scored]]:
    """The three named picks (they may coincide -- see choose_options)."""
    if not cands:
        return {"calmest": None, "balanced": None, "fastest": None}
    budgeted = within_budget(cands, lambda_minutes)
    front = pareto_front(budgeted) or budgeted
    return {
        "calmest": min(front, key=lambda s: (s.load, s.commitment_minutes)),
        "fastest": min(front, key=lambda s: (s.commitment_minutes, s.load)),
        "balanced": min(front, key=lambda s: s.cost),
    }


def within_budget(cands: List[Scored], lambda_minutes: float) -> List[Scored]:
    """Options that cost no more extra time than the person said they'd trade.

    The profile slider reads "extra minutes I'd trade for calm", so suggesting
    someone leave 106 minutes early when they said 40 is not a calmer plan,
    it's a worse one. Budget measured against the latest workable departure.
    """
    if not cands:
        return []
    least = min(s.commitment_minutes for s in cands)
    budget = least + max(5.0, lambda_minutes)
    keep = [s for s in cands if s.commitment_minutes <= budget]
    return keep or cands


def choose_options(cands: List[Scored], max_n: int = 3,
                   lambda_minutes: float = 35.0) -> List[Tuple[str, Scored]]:
    """Up to `max_n` genuinely DIFFERENT options, best first.

    calmest / balanced / fastest can legitimately be the same train -- if you
    leave after the peak, leaving latest is also calmest and there is no
    trade-off to show. Rather than print one option three times, we dedupe and
    then fill with other routes or other departures, so the person still sees
    real choices.
    """
    if not cands:
        return []
    budgeted = within_budget(cands, lambda_minutes)
    front = pareto_front(budgeted) or budgeted
    picks: List[Tuple[str, Scored]] = []
    taken = set()

    def sig(s: Scored):
        return (s.depart, s.itinerary.line_signature)

    def add(key: str, s: Optional[Scored]) -> bool:
        if s is None or sig(s) in taken:
            return False
        taken.add(sig(s))
        picks.append((key, s))
        return True

    calmest = min(front, key=lambda s: (s.load, s.commitment_minutes))
    fastest = min(front, key=lambda s: (s.commitment_minutes, s.load))
    balanced = min(front, key=lambda s: s.cost)

    add("calmest", calmest)
    add("fastest", fastest)
    add("balanced", balanced)

    # Fill with the best option on each route we have not shown yet: a
    # different line is the most useful kind of alternative.
    if len(picks) < max_n:
        shown_routes = {s.itinerary.line_signature for _k, s in picks}
        per_route: Dict[Tuple[str, ...], Scored] = {}
        for s in budgeted:
            rsig = s.itinerary.line_signature
            if rsig in shown_routes:
                continue
            if rsig not in per_route or s.cost < per_route[rsig].cost:
                per_route[rsig] = s
        for s in sorted(per_route.values(), key=lambda x: x.cost):
            if len(picks) >= max_n:
                break
            add("alt_route", s)

    # Still short: offer another departure time off the front.
    if len(picks) < max_n:
        for s in sorted(front, key=lambda x: x.cost):
            if len(picks) >= max_n:
                break
            add("alt_time", s)

    # Earliest departure first, which reads calmest -> fastest as in the design.
    picks.sort(key=lambda kv: (-kv[1].commitment_minutes, kv[1].load))
    return picks[:max_n]
