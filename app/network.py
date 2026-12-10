# -*- coding: utf-8 -*-
"""The transit graph: loading, station lookup, centrality and route search.

A node is (line_id, station_index). Edges are either a ride to the adjacent
station on the same line, or a transfer to another line at the same station.

Route search is Dijkstra with a transfer penalty, plus line-banning to produce
genuinely distinct alternatives (not near-duplicates of one path).
"""
from __future__ import annotations

import heapq
import json
import math
import os
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import config

# Stations that anchor "central Tokyo" for the crowding model. Morning trains
# fill up as they approach these; evening trains empty out leaving them.
CBD_ANCHORS = ["Otemachi", "Tokyo", "Ginza", "Kasumigaseki", "Nihombashi", "Hibiya"]

# Station dwell is NOT added on top of a hop: the per-line speeds are fitted
# against published end-to-end journey times, which already include every
# intermediate stop, so the dwell is baked into each hop. Adding it again
# inflated long rides by ~20%.
DWELL_SECONDS = 0
# Added to every transfer on top of the walk, for the "find the platform" cost.
TRANSFER_OVERHEAD_SECONDS = 60

ALLOW_CHALLENGE = os.environ.get("ODPT_ALLOW_CHALLENGE", "0") == "1"


def norm(name: str) -> str:
    """Loose station-name match: case, spacing, punctuation and width folded."""
    s = unicodedata.normalize("NFKC", (name or "").strip())
    s = s.lower().replace("station", "").replace("駅", "")
    for ch in " \t-_'’·.":
        s = s.replace(ch, "")
    return s


@dataclass
class Leg:
    line_id: str
    line_name_en: str
    line_name_ja: str
    line_colour: str
    cars: int
    from_index: int
    to_index: int
    from_en: str
    from_ja: str
    to_en: str
    to_ja: str
    stops: int
    seconds: int
    # mean centrality of the stations passed, 0..1 -- drives the crowding model
    centrality: float = 0.0
    # -1..+1: +1 = heading toward CBD, -1 = heading away from CBD, 0 = tangential
    toward_cbd: float = 0.0
    # True when boarding at either terminus of the line (index 1 or N)
    from_is_terminus: bool = False
    # 0..1 overlap with the line's MLIT surveyed most-congested section
    bottleneck: float = 0.0


@dataclass
class Transfer:
    station_en: str
    station_ja: str
    from_line: str
    to_line: str
    minutes: int
    corridor_load: float
    note: str


@dataclass
class Itinerary:
    legs: List[Leg] = field(default_factory=list)
    transfers: List[Transfer] = field(default_factory=list)

    @property
    def ride_seconds(self) -> int:
        return sum(l.seconds for l in self.legs)

    @property
    def transfer_seconds(self) -> int:
        return sum(t.minutes * 60 + TRANSFER_OVERHEAD_SECONDS for t in self.transfers)

    @property
    def total_seconds(self) -> int:
        return self.ride_seconds + self.transfer_seconds

    @property
    def line_signature(self) -> Tuple[str, ...]:
        return tuple(l.line_id for l in self.legs)

    @property
    def n_transfers(self) -> int:
        return len(self.transfers)


class Network:
    def __init__(self, raw: dict):
        self.raw = raw
        self.lines: Dict[str, dict] = raw["lines"]
        self.transfer_rows: List[dict] = raw["transfers"]
        self.meta = raw.get("_meta", {})

        # station_index lookup
        self._by_line_index: Dict[Tuple[str, int], dict] = {}
        self._nodes_by_norm: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        self._display: Dict[str, Tuple[str, str]] = {}
        for lid, ln in self.lines.items():
            for st in ln["stations"]:
                self._by_line_index[(lid, st["index"])] = st
                n = norm(st["name_en"])
                self._nodes_by_norm[n].append((lid, st["index"]))
                self._display.setdefault(n, (st["name_en"], st["name_ja"]))
                nj = norm(st["name_ja"])
                if nj != n:
                    self._nodes_by_norm[nj].append((lid, st["index"]))
                    self._display.setdefault(nj, (st["name_en"], st["name_ja"]))

        # transfer adjacency
        self._transfers: Dict[Tuple[str, int], List[Tuple[Tuple[str, int], Transfer]]] = defaultdict(list)
        for row in self.transfer_rows:
            n = norm(row["station_en"])
            a = self._find_node(row["from_line"], n)
            b = self._find_node(row["to_line"], n)
            if not a or not b:
                continue
            t_ab = Transfer(row["station_en"], row["station_ja"], row["from_line"],
                            row["to_line"], row["minutes"], row["corridor_load"], row.get("note", ""))
            t_ba = Transfer(row["station_en"], row["station_ja"], row["to_line"],
                            row["from_line"], row["minutes"], row["corridor_load"], row.get("note", ""))
            self._transfers[a].append((b, t_ab))
            self._transfers[b].append((a, t_ba))

        self.centrality = self._compute_centrality()
        self._bottleneck_span = self._load_bottleneck_spans()

    def _load_bottleneck_spans(self) -> Dict[str, Tuple[int, int]]:
        spans: Dict[str, Tuple[int, int]] = {}
        try:
            with open(config.DATA / "congestion_rates.json", encoding="utf-8") as f:
                raw = json.load(f).get("lines", {})
        except (OSError, ValueError):
            return spans
        for lid, row in raw.items():
            sec = row.get("section") or ""
            if "→" not in sec or lid not in self.lines:
                continue
            a_raw, b_raw = sec.split("→", 1)
            a_name = a_raw.split("(")[0].strip()
            b_name = b_raw.split("(")[0].strip()
            na = self._find_node(lid, norm(a_name))
            nb = self._find_node(lid, norm(b_name))
            if na and nb:
                spans[lid] = (min(na[1], nb[1]), max(na[1], nb[1]))
        return spans

    def leg_bottleneck(self, line_id: str, i: int, j: int) -> float:
        span = self._bottleneck_span.get(line_id)
        if not span:
            return 0.0
        b_lo, b_hi = span
        lo, hi = min(i, j), max(i, j)
        overlap = max(0, min(hi, b_hi) - max(lo, b_lo))
        if overlap <= 0:
            return 0.0
        span_len = max(1, b_hi - b_lo)
        return min(1.0, overlap / float(span_len))

    # ------------------------------------------------------------------ lookup
    def _find_node(self, line_id: str, nname: str) -> Optional[Tuple[str, int]]:
        for (lid, idx) in self._nodes_by_norm.get(nname, []):
            if lid == line_id:
                return (lid, idx)
        return None

    def station_nodes(self, name: str) -> List[Tuple[str, int]]:
        return list(self._nodes_by_norm.get(norm(name), []))

    def display_name(self, name: str) -> Tuple[str, str]:
        return self._display.get(norm(name), (name, name))

    def known_stations(self) -> List[dict]:
        out, seen = [], set()
        for lid, ln in self.lines.items():
            if not self.line_allowed(lid):
                continue
            for st in ln["stations"]:
                k = norm(st["name_en"])
                if k in seen:
                    continue
                seen.add(k)
                out.append({"en": st["name_en"], "ja": st["name_ja"]})
        return sorted(out, key=lambda x: x["en"])

    def line_allowed(self, line_id: str) -> bool:
        tier = self.lines[line_id].get("licence", "unknown")
        if tier == "challenge" and not ALLOW_CHALLENGE:
            return False
        return True

    # -------------------------------------------------------------- centrality
    def _compute_centrality(self) -> Dict[Tuple[str, int], float]:
        """Hop distance to the nearest CBD anchor, as a 0..1 centrality score.

        BFS over ride+transfer edges, so it reflects the real network shape
        rather than a hand-written list of "busy" stations.
        """
        dist: Dict[Tuple[str, int], int] = {}
        q = deque()
        for a in CBD_ANCHORS:
            for node in self.station_nodes(a):
                if node not in dist:
                    dist[node] = 0
                    q.append(node)
        while q:
            node = q.popleft()
            d = dist[node]
            lid, idx = node
            n_st = len(self.lines[lid]["stations"])
            nbrs = []
            if idx > 1:
                nbrs.append((lid, idx - 1))
            if idx < n_st:
                nbrs.append((lid, idx + 1))
            for nb, _t in self._transfers.get(node, []):
                nbrs.append(nb)
            for nb in nbrs:
                if nb not in dist:
                    dist[nb] = d + 1
                    q.append(nb)
        if not dist:
            return {}
        # exp decay: at the CBD 1.0, ~0.55 eight stops out, ~0.3 fifteen out
        return {node: math.exp(-d / 7.0) for node, d in dist.items()}

    def leg_centrality(self, line_id: str, i: int, j: int) -> float:
        lo, hi = min(i, j), max(i, j)
        vals = [self.centrality.get((line_id, k), 0.3) for k in range(lo, hi + 1)]
        return sum(vals) / len(vals) if vals else 0.3

    # ------------------------------------------------------------ route search
    def _dijkstra(self, starts, goals, banned_lines=frozenset(),
                  transfer_penalty=210):
        goal_set = set(goals)
        pq = [(0, s, None) for s in starts if s[0] not in banned_lines]
        heapq.heapify(pq)
        best: Dict[Tuple[str, int], int] = {}
        prev: Dict[Tuple[str, int], Tuple] = {}
        for _, s, _p in pq:
            best[s] = 0
        while pq:
            cost, node, _ = heapq.heappop(pq)
            if cost > best.get(node, 1 << 60):
                continue
            if node in goal_set:
                return node, prev, cost
            lid, idx = node
            n_st = len(self.lines[lid]["stations"])
            cand = []
            if idx > 1:
                cand.append(((lid, idx - 1),
                             self.hop_seconds(lid, idx - 1, idx) + DWELL_SECONDS,
                             ("ride", None)))
            if idx < n_st:
                cand.append(((lid, idx + 1),
                             self.hop_seconds(lid, idx, idx + 1) + DWELL_SECONDS,
                             ("ride", None)))
            for nb, t in self._transfers.get(node, []):
                if nb[0] in banned_lines or not self.line_allowed(nb[0]):
                    continue
                cand.append((nb, t.minutes * 60 + TRANSFER_OVERHEAD_SECONDS + transfer_penalty,
                             ("transfer", t)))
            for nb, w, kind in cand:
                nc = cost + w
                if nc < best.get(nb, 1 << 60):
                    best[nb] = nc
                    prev[nb] = (node, kind)
                    heapq.heappush(pq, (nc, nb, kind))
        return None, prev, None

    def _reconstruct(self, end, prev, starts) -> Optional[Itinerary]:
        chain = []
        node = end
        start_set = set(starts)
        while node not in start_set:
            if node not in prev:
                return None
            pnode, kind = prev[node]
            chain.append((pnode, node, kind))
            node = pnode
        chain.reverse()
        if not chain:
            return None

        it = Itinerary()
        cur_line = None
        cur_from = None
        cur_to = None
        for pnode, nnode, (kind, payload) in chain:
            if kind == "ride":
                if cur_line is None:
                    cur_line, cur_from, cur_to = pnode[0], pnode[1], nnode[1]
                else:
                    cur_to = nnode[1]
            else:  # transfer
                if cur_line is not None and cur_from != cur_to:
                    it.legs.append(self._mk_leg(cur_line, cur_from, cur_to))
                it.transfers.append(payload)
                cur_line, cur_from, cur_to = nnode[0], nnode[1], nnode[1]
        if cur_line is not None and cur_from != cur_to:
            it.legs.append(self._mk_leg(cur_line, cur_from, cur_to))
        if not it.legs:
            return None
        # a transfer recorded before any ride, or trailing, is noise
        it.transfers = it.transfers[: max(0, len(it.legs) - 1)]
        return it

    def hop_seconds(self, line_id: str, i: int, j: int) -> int:
        """Travel time for one hop, from the real station spacing where we have
        it. Falls back to the line average, then to a flat default."""
        ln = self.lines[line_id]
        lst = ln.get("hop_seconds_list")
        lo = min(i, j)
        if lst and 1 <= lo <= len(lst):
            return int(lst[lo - 1])
        return int(ln.get("hop_seconds", 115))

    def ride_seconds(self, line_id: str, i: int, j: int) -> int:
        """Sum of the real hops between two stations, plus intermediate dwells."""
        lo, hi = min(i, j), max(i, j)
        total = sum(self.hop_seconds(line_id, k, k + 1) for k in range(lo, hi))
        total += DWELL_SECONDS * max(0, (hi - lo) - 1)
        return max(total, 60)

    def _mk_leg(self, line_id: str, i: int, j: int) -> Leg:
        ln = self.lines[line_id]
        a = self._by_line_index[(line_id, i)]
        b = self._by_line_index[(line_id, j)]
        stops = abs(j - i)
        secs = self.ride_seconds(line_id, i, j)
        c_from = self.centrality.get((line_id, i), 0.3)
        c_to = self.centrality.get((line_id, j), 0.3)
        toward_cbd = max(-1.0, min(1.0, (c_to - c_from) / 0.25))
        n_stations = len(ln["stations"])
        return Leg(line_id=line_id, line_name_en=ln["name_en"], line_name_ja=ln["name_ja"],
                   line_colour=ln.get("colour", "#2F6F6A"), cars=ln.get("cars", 10),
                   from_index=i, to_index=j,
                   from_en=a["name_en"], from_ja=a["name_ja"],
                   to_en=b["name_en"], to_ja=b["name_ja"],
                   stops=stops, seconds=max(secs, 60),
                   centrality=self.leg_centrality(line_id, i, j),
                   toward_cbd=toward_cbd,
                   from_is_terminus=(i == 1 or i == n_stations),
                   bottleneck=self.leg_bottleneck(line_id, i, j))

    def routes(self, origin: str, dest: str, max_routes: int = 4) -> List[Itinerary]:
        starts = [n for n in self.station_nodes(origin) if self.line_allowed(n[0])]
        goals = [n for n in self.station_nodes(dest) if self.line_allowed(n[0])]
        if not starts or not goals:
            return []

        found: List[Itinerary] = []
        seen_sig = set()

        def try_ban(banned):
            end, prev, _ = self._dijkstra(starts, goals, banned_lines=frozenset(banned))
            if end is None:
                return
            it = self._reconstruct(end, prev, starts)
            if it and it.line_signature not in seen_sig:
                seen_sig.add(it.line_signature)
                found.append(it)

        try_ban(set())
        if found:
            # ban each line of the best route in turn -> structurally different routes
            for lid in list(found[0].line_signature):
                if len(found) >= max_routes:
                    break
                try_ban({lid})
            # and one more pass banning pairs from the best route
            base = list(found[0].line_signature)
            for a in base:
                for b in base:
                    if len(found) >= max_routes:
                        break
                    if a != b:
                        try_ban({a, b})
        found.sort(key=lambda i: (i.total_seconds, i.n_transfers))
        return found[:max_routes]


_NET: Optional[Network] = None


def get_network(force_reload: bool = False) -> Network:
    global _NET
    if _NET is None or force_reload:
        with open(config.DATA / "network.json", encoding="utf-8") as f:
            _NET = Network(json.load(f))
    return _NET
