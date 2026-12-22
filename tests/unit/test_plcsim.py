"""Unit tests for the simulator's building blocks (pytest)."""
import pytest

from plcsim import CONCENTRATOR, DataConcentrator, Link, PlcNetwork, Reading, SmartMeter


# ---------- readings ----------
def test_reading_with_valid_crc_is_valid():
    assert Reading.build("M1", "1.8.0", 1234, 900).is_valid()


def test_flipped_bit_breaks_the_crc():
    assert not Reading.build("M1", "1.8.0", 1234, 900).corrupted().is_valid()


def test_energy_register_never_goes_down():
    m = SmartMeter("M1", 10, 0, load_w=1000)
    values = []
    for t in range(1, 6):
        m.advance(900, t * 900)
        values.append(m.read().value_wh)
    assert values == sorted(values) and values[-1] == 1250


def test_meter_without_reading_raises():
    with pytest.raises(RuntimeError):
        SmartMeter("M1", 0, 0).read()


# ---------- links ----------
@pytest.mark.parametrize("snr_low, snr_high", [(0, 6), (6, 12), (-5, 20)])
def test_better_snr_means_better_link(snr_low, snr_high):
    assert Link("a", "b", snr_low).success_probability < Link("a", "b", snr_high).success_probability


def test_noise_lowers_link_quality():
    net = PlcNetwork()
    net.add_meter(SmartMeter("M1", 80, 0))
    quiet = net.link(CONCENTRATOR, "M1").success_probability
    net.set_noise(15)
    noisy = net.link(CONCENTRATOR, "M1").success_probability
    assert noisy < quiet


def test_no_link_beyond_max_range():
    net = PlcNetwork()
    net.add_meter(SmartMeter("FAR", PlcNetwork.MAX_RANGE_M + 1, 0))
    assert net.link(CONCENTRATOR, "FAR") is None
    assert net.route("FAR") is None


# ---------- routing ----------
def test_far_meter_routes_through_a_relay():
    net = PlcNetwork()
    net.add_meter(SmartMeter("NEAR", 100, 0))
    net.add_meter(SmartMeter("FAR", 200, 0))
    assert net.route("FAR") == [CONCENTRATOR, "NEAR", "FAR"]


def test_hop_limit_is_respected():
    net = PlcNetwork(max_hops=2)
    for i in range(4):
        net.add_meter(SmartMeter(f"L{i}", 100 * (i + 1), 0))
    assert net.hops("L1") == 2
    assert net.route("L2") is None


def test_removing_a_relay_cuts_or_reroutes_dependents():
    net = PlcNetwork()
    net.add_meter(SmartMeter("NEAR", 100, 0))
    net.add_meter(SmartMeter("FAR", 200, 0))
    net.remove_meter("NEAR")
    assert net.route("FAR") is None          # nothing else in range: honestly unreachable


# ---------- concentrator ----------
def test_same_seed_gives_same_campaign():
    def run():
        net = PlcNetwork(seed=3)
        for i in range(20):
            net.add_meter(SmartMeter(f"M{i}", 30 * (i % 5 + 1), 30 * (i // 5)))
        net.set_noise(15)
        for m in net.meters.values():
            m.advance(900, 900)
        r = DataConcentrator(net).run_campaign()
        return r.collected, r.failed, r.rejected_crc, r.duration_ms
    assert run() == run()


def test_duplicate_reading_is_stored_once():
    dc = DataConcentrator(PlcNetwork())
    r = Reading.build("M1", "1.8.0", 100, 900)
    assert dc.accept(r) and dc.accept(r)
    assert len(dc.store["M1"]) == 1


def test_decreasing_index_is_refused_and_flagged():
    dc = DataConcentrator(PlcNetwork())
    dc.accept(Reading.build("M1", "1.8.0", 500, 900))
    assert not dc.accept(Reading.build("M1", "1.8.0", 400, 1800))
    assert "index went down" in dc.anomalies[0]
