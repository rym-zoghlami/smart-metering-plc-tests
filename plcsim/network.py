"""A simple power-line communication (PLC) mesh.

Not a physical model: just enough behaviour to test what matters on a real PLC network.
- Link quality depends on distance and on the noise on the line (SNR in dB).
- Meters relay for each other (multi-hop) up to a hop limit, as in G3-PLC-style meshes.
- Routes are chosen by expected transmission count (ETX), and recomputed when the
  topology or the noise changes.
"""
from __future__ import annotations

import heapq
import math
import random
from dataclasses import dataclass

from .meter import SmartMeter

CONCENTRATOR = "DC"          # the data concentrator, root of the mesh


@dataclass
class Link:
    a: str
    b: str
    snr_db: float

    @property
    def success_probability(self) -> float:
        """Chance that one frame crosses this hop. Logistic curve centred on 6 dB."""
        return 1.0 / (1.0 + math.exp(-(self.snr_db - 6.0) / 1.5))


class PlcNetwork:
    TX_LEVEL_DB = 40.0        # signal level at 0 m
    LOSS_DB_PER_M = 0.2       # attenuation along the cable
    MAX_RANGE_M = 120.0       # no direct link beyond this
    MIN_LINK_PROBABILITY = 0.05

    def __init__(self, seed: int = 42, max_hops: int = 7):
        self.rng = random.Random(seed)
        self.max_hops = max_hops
        self.nodes: dict[str, tuple[float, float]] = {CONCENTRATOR: (0.0, 0.0)}
        self.meters: dict[str, SmartMeter] = {}
        self.noise_db = 0.0                        # noise everywhere on the grid
        self.local_noise_db: dict[str, float] = {}  # extra noise near a node
        self.routes: dict[str, list[str]] = {}

    # ---------- topology ----------
    def add_meter(self, meter: SmartMeter) -> None:
        self.meters[meter.meter_id] = meter
        self.nodes[meter.meter_id] = (meter.x, meter.y)
        self.refresh_routes()

    def remove_meter(self, meter_id: str) -> None:
        """A meter disappears (power cut, replaced): meters that relayed through it must re-route."""
        self.meters.pop(meter_id)
        self.nodes.pop(meter_id)
        self.local_noise_db.pop(meter_id, None)
        self.refresh_routes()

    def move_meter(self, meter_id: str, x: float, y: float) -> None:
        m = self.meters[meter_id]
        m.x, m.y = x, y
        self.nodes[meter_id] = (x, y)
        self.refresh_routes()

    # ---------- noise ----------
    def set_noise(self, noise_db: float) -> None:
        self.noise_db = float(noise_db)
        self.refresh_routes()

    def set_local_noise(self, node_id: str, noise_db: float) -> None:
        self.local_noise_db[node_id] = float(noise_db)
        self.refresh_routes()

    # ---------- links and routes ----------
    def distance(self, a: str, b: str) -> float:
        (xa, ya), (xb, yb) = self.nodes[a], self.nodes[b]
        return math.hypot(xa - xb, ya - yb)

    def link(self, a: str, b: str) -> Link | None:
        d = self.distance(a, b)
        if d > self.MAX_RANGE_M:
            return None
        noise = self.noise_db + max(self.local_noise_db.get(a, 0.0), self.local_noise_db.get(b, 0.0))
        snr = self.TX_LEVEL_DB - self.LOSS_DB_PER_M * d - noise
        link = Link(a, b, snr)
        return link if link.success_probability >= self.MIN_LINK_PROBABILITY else None

    def refresh_routes(self) -> None:
        """Dijkstra from the concentrator on ETX (sum of 1/p), limited to max_hops."""
        best: dict[str, tuple[float, list[str]]] = {CONCENTRATOR: (0.0, [CONCENTRATOR])}
        queue: list[tuple[float, str]] = [(0.0, CONCENTRATOR)]
        while queue:
            cost, node = heapq.heappop(queue)
            if cost > best[node][0]:
                continue
            path = best[node][1]
            if len(path) - 1 >= self.max_hops:
                continue
            for other in self.nodes:
                if other in path:
                    continue
                lk = self.link(node, other)
                if lk is None:
                    continue
                new_cost = cost + 1.0 / lk.success_probability
                if other not in best or new_cost < best[other][0]:
                    best[other] = (new_cost, path + [other])
                    heapq.heappush(queue, (new_cost, other))
        # route = list of nodes from the concentrator to the meter
        self.routes = {n: p for n, (_, p) in best.items() if n != CONCENTRATOR}

    def route(self, meter_id: str) -> list[str] | None:
        return self.routes.get(meter_id)

    def hops(self, meter_id: str) -> int | None:
        r = self.route(meter_id)
        return None if r is None else len(r) - 1

    def transmit_hop(self, a: str, b: str) -> tuple[bool, bool]:
        """One frame over one hop. Returns (delivered, corrupted).
        A weak link sometimes delivers a corrupted frame instead of nothing."""
        lk = self.link(a, b)
        if lk is None:
            return False, False
        if self.rng.random() < lk.success_probability:
            return True, False
        corrupted = self.rng.random() < 0.3      # part of the failures arrive damaged
        return corrupted, corrupted
