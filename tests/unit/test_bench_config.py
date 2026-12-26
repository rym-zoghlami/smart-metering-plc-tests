"""PLC lab bench model behind the GUI: wiring rules, PLC levels, relays, link quality, scenarios."""
import pytest

from benchgui.bench import (
    PRESETS, BenchConfig, Noise, ScenarioStep, per_from_snr, per_vs_snr, ping_campaign, preset,
    run_scenario,
)


@pytest.fixture
def bus():
    return preset("Bus – 3 PLC levels")


# ---------- wiring rules ----------
def test_every_preset_except_empty_is_valid():
    for name in PRESETS:
        errors, _ = preset(name).check()
        assert (errors == []) == (name != "Empty"), (name, errors)


def test_an_attenuator_cannot_sit_on_two_branches(bus):
    with pytest.raises(ValueError, match="already on another branch"):
        bus.connect("LISN5", "LISN6", "ATT1")


def test_a_lisn_cannot_be_wired_to_itself(bus):
    with pytest.raises(ValueError):
        bus.connect("LISN2", "LISN2")


def test_two_phases_wired_together_is_a_short_circuit_error(bus):
    bus.phases["L2"] = "LISN4"                         # LISN4 is already fed by L1
    errors, _ = bus.check()
    assert any("L1 and L2" in e and "short-circuit" in e for e in errors)


def test_a_row_on_an_unfed_lisn_is_reported(bus):
    bus.rows["P2-R2"] = "LISN6"
    _, warnings = bus.check()
    assert any("P2-R2" in w and "not connected" in w for w in warnings)


def test_a_wiring_loop_is_reported(bus):
    bus.connect("LISN1", "LISN5")
    _, warnings = bus.check()
    assert any("loop" in w for w in warnings)


def test_an_out_of_range_attenuation_is_an_error(bus):
    bus.att_db["ATT2"] = 75
    errors, _ = bus.check()
    assert any("ATT2" in e and "range" in e for e in errors)


def test_a_config_with_no_dc_phase_is_an_error(bus):
    bus.phases["L1"] = None
    errors, _ = bus.check()
    assert any("No phase" in e for e in errors)


# ---------- PLC levels and link quality ----------
def test_plc_level_is_the_number_of_attenuators_crossed(bus):
    levels = {r: bus.row_link(r).level for r in ("P1-R1", "P1-R2", "P1-R3", "P2-R1")}
    assert levels == {"P1-R1": 1, "P1-R2": 1, "P1-R3": 2, "P2-R1": 3}


def test_a_direct_branch_adds_no_loss(bus):
    assert bus.row_link("P1-R1").loss_db == bus.row_link("P1-R2").loss_db == 6


def test_more_attenuation_means_lower_snr_and_higher_per(bus):
    before = bus.row_link("P1-R3")
    bus.att_db["ATT2"] += 10
    after = bus.row_link("P1-R3")
    assert after.snr_db == pytest.approx(before.snr_db - 10, abs=0.2) and after.per > before.per


def test_the_signal_takes_the_lowest_loss_path(bus):
    bus.connect("LISN1", "LISN5")                      # direct shortcut around 3 attenuators
    assert bus.row_link("P2-R1").loss_db == 0


def test_noise_reaches_far_meters_attenuated(bus):
    bus.noise["LISN5"] = Noise("white", 0)
    near_dc, at_noise = bus.noise_dbm_at("LISN1"), bus.noise_dbm_at("LISN5")
    assert at_noise > near_dc                          # 20 dB of attenuators in between


def test_narrowband_noise_hurts_less_than_white_noise(bus):
    bus.noise["LISN4"] = Noise("white", 0)
    white = bus.row_link("P1-R3").snr_db
    bus.noise["LISN4"] = Noise("narrowband", 0)
    assert bus.row_link("P1-R3").snr_db > white


def test_impulsive_noise_costs_frames_even_with_a_good_snr(bus):
    clean = bus.row_link("P1-R1").per
    bus.noise["LISN2"] = Noise("impulsive", -30)
    assert clean < 0.01 and bus.row_link("P1-R1").per >= 0.08


def test_a_row_on_an_unfed_lisn_has_no_link(bus):
    bus.rows["P2-R2"] = "LISN6"
    assert bus.row_link("P2-R2").per == 1.0


def test_per_curve_is_full_loss_below_0_db_and_clean_above_11_db():
    assert per_from_snr(-1) > 0.99 and per_from_snr(11) < 0.01


# ---------- relays, save / load ----------
def test_relays_follow_the_wiring(bus):
    relays = bus.relays()
    assert "K_ATT1_IN_LISN1_LISN2" in relays and "K_BYPASS_LISN2_LISN3" in relays
    assert "K_DC_L1_LISN1" in relays and "K_P2_R1_LISN5" in relays
    bus.disconnect("LISN4", "LISN5")
    assert not any("LISN4_LISN5" in r for r in bus.relays())


def test_save_then_load_gives_the_same_bench(bus):
    bus.noise["LISN3"] = Noise("narrowband", -6)
    again = BenchConfig.from_json(bus.to_json())
    assert again.relays() == bus.relays()
    assert again.row_link("P2-R1") == bus.row_link("P2-R1")


# ---------- campaigns ----------
def test_ping_campaign_matches_the_expected_per(bus):
    for res in ping_campaign(bus, pings_per_meter=200, seed=3):
        expected = bus.row_link(res.row).per
        assert abs(res.measured_per - expected) < 0.08, res


def test_scenario_records_the_attenuation_steps_and_restores_the_bench(bus):
    before = dict(bus.att_db)
    series = run_scenario(bus, [ScenarioStep("ATT1", 6, 5), ScenarioStep("ATT1", 20, 5)])
    p = dict(series["P1-R1"])
    assert p[0] < 0.01 and p[7] > 0.5                  # the second step degrades the link
    assert bus.att_db == before


def test_scenario_rejects_an_unknown_attenuator(bus):
    with pytest.raises(ValueError):
        run_scenario(bus, [ScenarioStep("ATT9", 10, 1)])


def test_per_vs_snr_curve_is_monotonic(bus):
    pts = per_vs_snr(bus, "P2-R1")
    pers = [per for _, per in pts]
    assert pers == sorted(pers, reverse=True) and len(pts) > 20


def test_stopping_the_noise_brings_the_per_back_to_its_clean_value(bus):
    clean = {r: bus.row_link(r).per for r in ("P1-R3", "P2-R1")}
    bus.noise["LISN4"] = Noise("white", 0)
    assert all(bus.row_link(r).per > clean[r] for r in clean)
    del bus.noise["LISN4"]
    assert {r: bus.row_link(r).per for r in clean} == clean
