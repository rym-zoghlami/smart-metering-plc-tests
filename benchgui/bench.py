"""A PLC lab test bench, modelled in software.

On a PLC performance lab, long field distances are reproduced on a table:
LISNs (line impedance stabilisation networks) carry the PLC signal, programmable
attenuators between them reproduce line losses, and every attenuator crossed moves
the signal to the next "PLC level". Relays decide which LISNs are wired together,
which attenuator sits on which branch, where each phase of the data concentrator (DC)
and each row of meters is plugged, and where noise is injected.

This module holds that configuration, checks it against the wiring rules, works out
the relays to close, and estimates the link quality (SNR -> packet error rate) that a
meter row would see. No Qt here: everything is unit-tested.

Generic model written for this portfolio: values are illustrative, not from any lab.
"""
from __future__ import annotations

import heapq
import json
import math
import random
from dataclasses import asdict, dataclass, field

# ---------- bench hardware (illustrative values) ----------
LISN_COUNT = 6
ATTENUATOR_COUNT = 5
PANELS = 2
ROWS_PER_PANEL = 3
METERS_PER_ROW = 8
PHASES = ("L1", "L2", "L3")
ATT_RANGE_DB = (0.0, 60.0)

# ---------- signal model ----------
SIGNAL_DBM = -10.0           # PLC signal level at the DC's LISN
BACKGROUND_NOISE_DBM = -36.0  # lab noise floor with no injection
NOISE_COUPLING_DB = 30.0     # loss between the noise generator and the line
NOISE_KINDS = ("white", "narrowband", "impulsive")
NARROWBAND_RELIEF_DB = 6.0   # a narrowband tone only hits part of the PLC band
IMPULSIVE_DUTY = 0.08        # share of frames hit by impulse bursts


def per_from_snr(snr_db: float) -> float:
    """Packet error rate vs SNR: ~100 % below 0 dB, ~0 % above 11 dB (logistic)."""
    return 1.0 / (1.0 + math.exp((snr_db - 5.0) / 1.2))


def lisns() -> list[str]:
    return [f"LISN{i}" for i in range(1, LISN_COUNT + 1)]


def attenuators() -> list[str]:
    return [f"ATT{i}" for i in range(1, ATTENUATOR_COUNT + 1)]


def meter_rows() -> list[str]:
    return [f"P{p}-R{r}" for p in range(1, PANELS + 1) for r in range(1, ROWS_PER_PANEL + 1)]


def _pair(a: str, b: str) -> str:
    return "~".join(sorted((a, b)))


@dataclass
class Noise:
    kind: str = "white"
    level_dbm: float = -10.0


@dataclass
class Branch:
    a: str
    b: str
    attenuator: str | None = None   # None = direct relay, no attenuation


@dataclass
class BenchConfig:
    name: str = "untitled"
    branches: list[Branch] = field(default_factory=list)
    att_db: dict[str, float] = field(default_factory=lambda: {a: 0.0 for a in attenuators()})
    phases: dict[str, str | None] = field(default_factory=lambda: {p: None for p in PHASES})
    rows: dict[str, str | None] = field(default_factory=lambda: {r: None for r in meter_rows()})
    noise: dict[str, Noise] = field(default_factory=dict)

    # ---------- wiring ----------
    def branch(self, a: str, b: str) -> Branch | None:
        key = _pair(a, b)
        return next((br for br in self.branches if _pair(br.a, br.b) == key), None)

    def connect(self, a: str, b: str, attenuator: str | None = None) -> None:
        if a == b:
            raise ValueError("A LISN cannot be wired to itself")
        if attenuator is not None and any(br.attenuator == attenuator for br in self.branches
                                          if _pair(br.a, br.b) != _pair(a, b)):
            raise ValueError(f"{attenuator} is already on another branch")
        existing = self.branch(a, b)
        if existing:
            existing.attenuator = attenuator
        else:
            self.branches.append(Branch(a, b, attenuator))

    def disconnect(self, a: str, b: str) -> None:
        self.branches = [br for br in self.branches if _pair(br.a, br.b) != _pair(a, b)]

    def free_attenuators(self) -> list[str]:
        used = {br.attenuator for br in self.branches}
        return [a for a in attenuators() if a not in used]

    def branch_loss(self, br: Branch) -> float:
        return self.att_db.get(br.attenuator, 0.0) if br.attenuator else 0.0

    # ---------- graph ----------
    def neighbours(self, node: str) -> list[tuple[str, Branch]]:
        out = []
        for br in self.branches:
            if br.a == node:
                out.append((br.b, br))
            elif br.b == node:
                out.append((br.a, br))
        return out

    def component(self, start: str) -> set[str]:
        seen, stack = {start}, [start]
        while stack:
            for nxt, _ in self.neighbours(stack.pop()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    def path(self, src: str, dst: str) -> tuple[float, list[Branch]] | None:
        """Lowest-loss path: the PLC signal always takes the least attenuated way."""
        best = {src: (0.0, [])}
        queue = [(0.0, src)]
        while queue:
            loss, node = heapq.heappop(queue)
            if node == dst:
                return best[node]
            if loss > best[node][0]:
                continue
            for nxt, br in self.neighbours(node):
                new = loss + self.branch_loss(br)
                if nxt not in best or new < best[nxt][0]:
                    best[nxt] = (new, best[node][1] + [br])
                    heapq.heappush(queue, (new, nxt))
        return None

    def phase_of(self, lisn: str) -> str | None:
        for ph, dc_lisn in self.phases.items():
            if dc_lisn and lisn in self.component(dc_lisn):
                return ph
        return None

    # ---------- rules ----------
    def check(self) -> tuple[list[str], list[str]]:
        """Returns (errors, warnings). Errors block loading the config on the bench."""
        errors: list[str] = []
        warnings: list[str] = []
        valid_lisns = set(lisns())

        used: dict[str, str] = {}
        for br in self.branches:
            for end in (br.a, br.b):
                if end not in valid_lisns:
                    errors.append(f"Unknown LISN {end}")
            if br.attenuator:
                if br.attenuator in used:
                    errors.append(f"{br.attenuator} is on two branches ({used[br.attenuator]} and {br.a}–{br.b})")
                used[br.attenuator] = f"{br.a}–{br.b}"
        for att, db in self.att_db.items():
            if not ATT_RANGE_DB[0] <= db <= ATT_RANGE_DB[1]:
                errors.append(f"{att} = {db} dB is outside the {ATT_RANGE_DB[0]:.0f}–{ATT_RANGE_DB[1]:.0f} dB range")

        dc_lisns = {ph: l for ph, l in self.phases.items() if l}
        if not dc_lisns:
            errors.append("No phase of the DC is plugged: nothing can be polled")
        for ph in PHASES:
            if ph not in dc_lisns:
                warnings.append(f"Phase {ph} is not used")
        phases = list(dc_lisns.items())
        for i, (p1, l1) in enumerate(phases):
            for p2, l2 in phases[i + 1:]:
                if l2 in self.component(l1):
                    errors.append(f"Phases {p1} and {p2} are wired together (short-circuit risk)")

        for row, lisn in self.rows.items():
            if lisn and self.phase_of(lisn) is None:
                warnings.append(f"Row {row} on {lisn} is not connected to the DC")
        if not any(self.rows.values()):
            warnings.append("No meter row is plugged")

        # a loop means two paths: allowed, but the signal will only use the lowest-loss one
        nodes = {n for br in self.branches for n in (br.a, br.b)}
        groups: list[set[str]] = []
        for n in nodes:
            if not any(n in g for g in groups):
                groups.append(self.component(n))
        if len(self.branches) > sum(len(g) - 1 for g in groups):   # a tree has nodes - 1 edges
            warnings.append("The wiring has a loop: the signal will take the lowest-loss path")

        for lisn in self.noise:
            if self.phase_of(lisn) is None:
                warnings.append(f"Noise on {lisn} has no effect: {lisn} is not connected to the DC")
        return errors, warnings

    # ---------- relays ----------
    def relays(self) -> list[str]:
        """Relays to close on the bench for this configuration (the command sent to the relay boards)."""
        closed = []
        for br in sorted(self.branches, key=lambda b: _pair(b.a, b.b)):
            closed.append(f"K_{br.a}_{br.b}")
            closed.append(f"K_{br.attenuator}_IN_{br.a}_{br.b}" if br.attenuator else f"K_BYPASS_{br.a}_{br.b}")
        for ph, lisn in self.phases.items():
            if lisn:
                closed.append(f"K_DC_{ph}_{lisn}")
        for row, lisn in self.rows.items():
            if lisn:
                closed.append(f"K_{row.replace('-', '_')}_{lisn}")
        for lisn in sorted(self.noise):
            closed.append(f"K_NOISE_{lisn}")
        return closed

    # ---------- link quality ----------
    def noise_dbm_at(self, lisn: str) -> float:
        """Background noise plus every injection that can reach this LISN, attenuated on the way."""
        powers_mw = [10 ** (BACKGROUND_NOISE_DBM / 10)]
        for src, nz in self.noise.items():
            p = self.path(src, lisn)
            if p is None:
                continue
            level = nz.level_dbm - NOISE_COUPLING_DB - p[0]
            if nz.kind == "narrowband":
                level -= NARROWBAND_RELIEF_DB
            powers_mw.append(10 ** (level / 10))
        return 10 * math.log10(sum(powers_mw))

    def impulsive_hit(self, lisn: str) -> float:
        return IMPULSIVE_DUTY if any(nz.kind == "impulsive" and self.path(src, lisn) is not None
                                     for src, nz in self.noise.items()) else 0.0

    def row_link(self, row: str) -> RowLink | None:
        lisn = self.rows.get(row)
        if not lisn:
            return None
        ph = self.phase_of(lisn)
        if ph is None:
            return RowLink(row, lisn, None, None, None, None, None, 1.0)
        dc = self.phases[ph]
        loss, branches = self.path(dc, lisn)
        level = sum(1 for br in branches if br.attenuator and self.branch_loss(br) > 0)
        rx = SIGNAL_DBM - loss
        snr_down = rx - self.noise_dbm_at(lisn)          # DC -> meter
        snr_up = rx - self.noise_dbm_at(dc)              # meter -> DC (same path back)
        snr = min(snr_down, snr_up)
        per = 1 - (1 - per_from_snr(snr_down)) * (1 - per_from_snr(snr_up))
        hit = max(self.impulsive_hit(lisn), self.impulsive_hit(dc))
        per = 1 - (1 - per) * (1 - hit)
        return RowLink(row, lisn, ph, level, loss, rx, snr, per)

    # ---------- save / load ----------
    def to_json(self) -> str:
        d = asdict(self)
        return json.dumps(d, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "BenchConfig":
        d = json.loads(text)
        cfg = cls(name=d.get("name", "untitled"))
        cfg.branches = [Branch(**b) for b in d.get("branches", [])]
        cfg.att_db.update({k: float(v) for k, v in d.get("att_db", {}).items()})
        cfg.phases.update(d.get("phases", {}))
        cfg.rows.update(d.get("rows", {}))
        cfg.noise = {k: Noise(**v) for k, v in d.get("noise", {}).items()}
        return cfg


@dataclass(frozen=True)
class RowLink:
    row: str
    lisn: str
    phase: str | None
    level: int | None        # PLC level = attenuators crossed
    loss_db: float | None
    rx_dbm: float | None
    snr_db: float | None
    per: float               # expected packet error rate (1.0 = no link)


# ---------- presets ----------
def preset(name: str) -> BenchConfig:
    cfg = BenchConfig(name=name)
    if name == "Bus – 3 PLC levels":
        cfg.connect("LISN1", "LISN2", "ATT1")
        cfg.connect("LISN2", "LISN3")
        cfg.connect("LISN3", "LISN4", "ATT2")
        cfg.connect("LISN4", "LISN5", "ATT3")
        cfg.att_db.update({"ATT1": 6, "ATT2": 6, "ATT3": 8})
        cfg.phases["L1"] = "LISN1"
        cfg.rows.update({"P1-R1": "LISN2", "P1-R2": "LISN3", "P1-R3": "LISN4", "P2-R1": "LISN5"})
    elif name == "Star – 4 branches":
        for i, att in zip(range(2, 6), ("ATT1", "ATT2", "ATT3", "ATT4")):
            cfg.connect("LISN1", f"LISN{i}", att)
        cfg.att_db.update({"ATT1": 4, "ATT2": 10, "ATT3": 16, "ATT4": 21})
        cfg.phases["L1"] = "LISN1"
        cfg.rows.update({"P1-R1": "LISN2", "P1-R2": "LISN3", "P1-R3": "LISN4", "P2-R1": "LISN5"})
    elif name == "Two phases":
        cfg.connect("LISN1", "LISN2", "ATT1")
        cfg.connect("LISN2", "LISN3", "ATT2")
        cfg.connect("LISN4", "LISN5", "ATT3")
        cfg.connect("LISN5", "LISN6", "ATT4")
        cfg.att_db.update({"ATT1": 6, "ATT2": 6, "ATT3": 10, "ATT4": 8})
        cfg.phases.update({"L1": "LISN1", "L2": "LISN4"})
        cfg.rows.update({"P1-R1": "LISN2", "P1-R2": "LISN3", "P2-R1": "LISN5", "P2-R2": "LISN6"})
    elif name != "Empty":
        raise ValueError(f"Unknown preset {name}")
    return cfg


PRESETS = ("Bus – 3 PLC levels", "Star – 4 branches", "Two phases", "Empty")


# ---------- campaigns ----------
@dataclass(frozen=True)
class PingResult:
    row: str
    sent: int
    received: int

    @property
    def measured_per(self) -> float:
        return 1 - self.received / self.sent if self.sent else 1.0


def ping_campaign(cfg: BenchConfig, pings_per_meter: int = 50, seed: int = 1) -> list[PingResult]:
    """Ping every meter of every plugged row, like a DC's ping test. Meters in a row get
    a small extra loss each (cable position), so they do not all behave the same."""
    rng = random.Random(seed)
    out = []
    for row in meter_rows():
        link = cfg.row_link(row)
        if link is None:
            continue
        received = 0
        if link.snr_db is not None:
            hit = max(cfg.impulsive_hit(link.lisn), cfg.impulsive_hit(cfg.phases[link.phase]))
            for m in range(METERS_PER_ROW):
                extra = 0.25 * m                                 # dB, further down the row
                per = 1 - (1 - per_from_snr(link.snr_db - extra)) * (1 - hit)
                received += sum(rng.random() >= per for _ in range(pings_per_meter))
        out.append(PingResult(row, pings_per_meter * METERS_PER_ROW, received))
    return out


@dataclass
class ScenarioStep:
    attenuator: str
    db: float
    minutes: int


def run_scenario(cfg: BenchConfig, steps: list[ScenarioStep]) -> dict[str, list[tuple[int, float]]]:
    """Apply attenuation steps one after the other (value held for its duration), like
    sudden loss changes in the field. Returns, per plugged row, (minute, PER) points.
    The configuration is restored afterwards."""
    saved = dict(cfg.att_db)
    series: dict[str, list[tuple[int, float]]] = {r: [] for r, l in cfg.rows.items() if l}
    t = 0
    try:
        for step in steps:
            if step.attenuator not in cfg.att_db:
                raise ValueError(f"Unknown attenuator {step.attenuator}")
            cfg.att_db[step.attenuator] = float(step.db)
            for _ in range(max(1, int(step.minutes))):
                for row in series:
                    series[row].append((t, cfg.row_link(row).per))
                t += 1
        for row in series:                               # last point closes the curve
            series[row].append((t, cfg.row_link(row).per))
    finally:
        cfg.att_db = saved
    return series


def per_vs_snr(cfg: BenchConfig, row: str) -> list[tuple[float, float]]:
    """Sweep the attenuation in front of a row (from removing up to 15 dB of it to adding
    25 dB more, never below 0 dB) and record (SNR, PER): the classic bench PER-vs-SNR curve."""
    link = cfg.row_link(row)
    if link is None or link.snr_db is None:
        return []
    pts = []
    extra = -min(link.loss_db, 15.0)
    while extra <= 25.0:
        snr = link.snr_db - extra
        pts.append((snr, per_from_snr(snr)))
        extra += 0.5
    return sorted(pts)
