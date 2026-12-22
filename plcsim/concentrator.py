"""Data concentrator: polls every meter over the PLC mesh and stores valid readings."""
from __future__ import annotations

from dataclasses import dataclass, field

from .meter import Reading
from .network import CONCENTRATOR, PlcNetwork

HOP_ATTEMPT_MS = 60       # air time of one frame on one hop


@dataclass
class CampaignResult:
    requested: int = 0
    collected: int = 0
    unreachable: list[str] = field(default_factory=list)   # no route at all
    failed: list[str] = field(default_factory=list)        # route, but retries exhausted
    rejected_crc: int = 0                                  # damaged frames detected and dropped
    duration_ms: int = 0

    @property
    def success_rate(self) -> float:
        return self.collected / self.requested if self.requested else 0.0


class DataConcentrator:
    def __init__(self, network: PlcNetwork, max_retries_per_hop: int = 3):
        self.network = network
        self.max_retries = max_retries_per_hop
        self.store: dict[str, list[Reading]] = {}
        self.anomalies: list[str] = []

    def _send_over_route(self, route: list[str], result: CampaignResult) -> bool:
        """Request goes down the route and the answer comes back up: 2 trips per hop."""
        hops = list(zip(route, route[1:]))
        for a, b in hops + [(b, a) for a, b in reversed(hops)]:
            for _ in range(self.max_retries + 1):
                result.duration_ms += HOP_ATTEMPT_MS
                delivered, corrupted = self.network.transmit_hop(a, b)
                if delivered and not corrupted:
                    break
                if corrupted:
                    result.rejected_crc += 1      # CRC check fails: frame dropped, retried
            else:
                return False
        return True

    def accept(self, reading: Reading) -> bool:
        """Store a reading only if it is intact, new, and does not go backwards."""
        if not reading.is_valid():
            return False
        history = self.store.setdefault(reading.meter_id, [])
        if history and reading.timestamp == history[-1].timestamp:
            return True                            # duplicate after a retry: keep one copy
        if history and reading.value_wh < history[-1].value_wh:
            self.anomalies.append(
                f"{reading.meter_id}: index went down {history[-1].value_wh} -> {reading.value_wh} Wh")
            return False
        history.append(reading)
        return True

    def run_campaign(self) -> CampaignResult:
        result = CampaignResult()
        for meter_id, meter in sorted(self.network.meters.items()):
            result.requested += 1
            route = self.network.route(meter_id)
            if route is None:
                result.unreachable.append(meter_id)
                continue
            if not self._send_over_route(route, result):
                result.failed.append(meter_id)
                continue
            if self.accept(meter.read()):
                result.collected += 1
        return result
