"""Smart meter model: an energy register and readings protected by a CRC."""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field

# OBIS code for "active energy import, total" (the main billing register).
OBIS_ENERGY_IMPORT = "1.8.0"


@dataclass(frozen=True)
class Reading:
    meter_id: str
    obis: str
    value_wh: int
    timestamp: int          # seconds since the start of the simulation
    crc: int

    @staticmethod
    def payload(meter_id: str, obis: str, value_wh: int, timestamp: int) -> bytes:
        return f"{meter_id}|{obis}|{value_wh}|{timestamp}".encode()

    @classmethod
    def build(cls, meter_id: str, obis: str, value_wh: int, timestamp: int) -> "Reading":
        crc = zlib.crc32(cls.payload(meter_id, obis, value_wh, timestamp))
        return cls(meter_id, obis, value_wh, timestamp, crc)

    def is_valid(self) -> bool:
        return zlib.crc32(self.payload(self.meter_id, self.obis, self.value_wh, self.timestamp)) == self.crc

    def corrupted(self) -> "Reading":
        """Same frame with one bit flipped in the value, as PLC noise would do. The CRC no longer matches."""
        return Reading(self.meter_id, self.obis, self.value_wh ^ 0b100, self.timestamp, self.crc)


@dataclass
class SmartMeter:
    meter_id: str
    x: float
    y: float
    load_w: int = 500                 # average consumption
    energy_wh: int = 0
    firmware: str = "1.0.0"
    history: list[Reading] = field(default_factory=list)

    def advance(self, seconds: int, now: int) -> None:
        """Consume energy for `seconds`. The register only ever goes up."""
        self.energy_wh += self.load_w * seconds // 3600
        self.history.append(Reading.build(self.meter_id, OBIS_ENERGY_IMPORT, self.energy_wh, now))

    def read(self) -> Reading:
        if not self.history:
            raise RuntimeError(f"Meter {self.meter_id} has no reading yet")
        return self.history[-1]
