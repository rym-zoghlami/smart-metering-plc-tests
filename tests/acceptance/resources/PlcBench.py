"""Robot Framework library that drives the simulator like a PLC test bench:
build a topology, inject noise, remove or move a meter, run a collection campaign, read the results."""
from robot.api import logger
from robot.api.deco import keyword, library

from plcsim import DataConcentrator, SmartMeter, PlcNetwork


@library(scope="TEST", auto_keywords=False)
class PlcBench:

    def __init__(self):
        self.net = None
        self.dc = None
        self.clock = 0
        self.last = None

    # ---------- setup ----------
    @keyword
    def set_up_grid_of_meters(self, count=50, spacing_m=40, per_row=10, seed=7, max_hops=7):
        """Meters on a grid: row r, column c at ((c+1)*spacing, r*spacing). The concentrator is at (0, 0)."""
        count, spacing_m, per_row = int(count), float(spacing_m), int(per_row)
        self.net = PlcNetwork(seed=int(seed), max_hops=int(max_hops))
        for i in range(count):
            x = spacing_m * (i % per_row + 1)
            y = spacing_m * (i // per_row)
            self.net.add_meter(SmartMeter(f"M{i:03d}", x, y, load_w=300 + 10 * i))
        self.dc = DataConcentrator(self.net)
        logger.info(f"Bench: {count} meters, spacing {spacing_m} m, seed {seed}")

    @keyword
    def set_up_line_of_meters(self, count, spacing_m, seed=7, max_hops=7):
        """Meters in a straight line away from the concentrator: forces multi-hop routes."""
        self.net = PlcNetwork(seed=int(seed), max_hops=int(max_hops))
        for i in range(int(count)):
            self.net.add_meter(SmartMeter(f"L{i:02d}", float(spacing_m) * (i + 1), 0))
        self.dc = DataConcentrator(self.net)

    # ---------- bench actions ----------
    @keyword
    def inject_noise(self, noise_db):
        self.net.set_noise(float(noise_db))
        logger.info(f"Noise on the whole grid: {noise_db} dB")

    @keyword
    def inject_local_noise(self, meter_id, noise_db):
        self.net.set_local_noise(meter_id, float(noise_db))

    @keyword
    def remove_meter(self, meter_id):
        self.net.remove_meter(meter_id)

    @keyword
    def move_meter(self, meter_id, x, y):
        self.net.move_meter(meter_id, float(x), float(y))

    @keyword
    def let_time_pass(self, minutes=15):
        seconds = int(minutes) * 60
        self.clock += seconds
        for meter in self.net.meters.values():
            meter.advance(seconds, self.clock)

    @keyword
    def run_collection_campaign(self):
        self.let_time_pass(15)
        self.last = self.dc.run_campaign()
        r = self.last
        logger.info(f"Campaign: {r.collected}/{r.requested} collected ({r.success_rate:.1%}), "
                    f"failed={r.failed}, unreachable={r.unreachable}, crc_rejected={r.rejected_crc}, "
                    f"duration={r.duration_ms} ms")
        return r

    # ---------- observations ----------
    @keyword
    def success_rate_should_be_at_least(self, percent):
        rate = self.last.success_rate * 100
        if rate < float(percent):
            raise AssertionError(f"Success rate {rate:.1f}% is below {percent}% "
                                 f"(failed={self.last.failed}, unreachable={self.last.unreachable})")

    @keyword
    def every_meter_should_be_accounted_for(self):
        """No silent loss: each meter is either collected, failed or unreachable."""
        r = self.last
        on_bench = len(self.net.meters)          # the truth is the bench, not the report's own total
        total = r.collected + len(r.failed) + len(r.unreachable)
        if total != on_bench or r.requested != on_bench:
            raise AssertionError(f"{on_bench} meters on the bench, report accounts for {total} "
                                 f"(requested={r.requested})")

    @keyword
    def campaign_should_take_less_than(self, seconds):
        if self.last.duration_ms > float(seconds) * 1000:
            raise AssertionError(f"Campaign took {self.last.duration_ms} ms, budget is {seconds} s")

    @keyword
    def meter_should_be_reachable(self, meter_id):
        if self.net.route(meter_id) is None:
            raise AssertionError(f"{meter_id} has no route to the concentrator")

    @keyword
    def meter_should_be_reported_unreachable(self, meter_id):
        if meter_id not in self.last.unreachable:
            raise AssertionError(f"{meter_id} should be in the unreachable list: {self.last.unreachable}")

    @keyword
    def route_of_meter_should_not_use(self, meter_id, relay_id):
        route = self.net.route(meter_id)
        if route and relay_id in route:
            raise AssertionError(f"{meter_id} still routes through {relay_id}: {route}")

    @keyword
    def get_route(self, meter_id):
        return self.net.route(meter_id)

    @keyword
    def get_hops(self, meter_id):
        return self.net.hops(meter_id)

    @keyword
    def find_a_relay_meter(self):
        """A meter that at least one other meter routes through."""
        for route in self.net.routes.values():
            if len(route) > 2:
                return route[1]
        raise AssertionError("No meter is used as a relay in this topology")

    @keyword
    def meters_routed_through(self, relay_id):
        return sorted(m for m, r in self.net.routes.items() if relay_id in r[1:-1])

    @keyword
    def stored_index_should_never_decrease(self):
        for meter_id, readings in self.dc.store.items():
            values = [r.value_wh for r in readings]
            if values != sorted(values):
                raise AssertionError(f"{meter_id}: index decreased {values}")

    @keyword
    def stored_readings_should_all_be_intact(self):
        bad = [r for rs in self.dc.store.values() for r in rs if not r.is_valid()]
        if bad:
            raise AssertionError(f"{len(bad)} corrupted reading(s) were stored")

    @keyword
    def offer_corrupted_reading(self, meter_id):
        """Feed a frame with a flipped bit straight to the concentrator: the CRC must catch it."""
        return self.dc.accept(self.net.meters[meter_id].read().corrupted())

    @keyword
    def offer_reading_with_lower_index(self, meter_id):
        from plcsim import Reading, OBIS_ENERGY_IMPORT
        last = self.dc.store[meter_id][-1]
        return self.dc.accept(Reading.build(meter_id, OBIS_ENERGY_IMPORT, last.value_wh - 100, last.timestamp + 60))

    @keyword
    def offer_last_reading_again(self, meter_id):
        return self.dc.accept(self.dc.store[meter_id][-1])

    @keyword
    def stored_reading_count(self, meter_id):
        return len(self.dc.store.get(meter_id, []))

    @keyword
    def anomalies_should_mention(self, text):
        if not any(text in a for a in self.dc.anomalies):
            raise AssertionError(f"No anomaly mentions '{text}': {self.dc.anomalies}")
