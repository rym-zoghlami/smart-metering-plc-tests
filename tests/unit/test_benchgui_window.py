"""GUI tests, run headless (QT_QPA_PLATFORM=offscreen). Skipped if PySide6 is not installed."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from benchgui.app import BenchWindow, Box  # noqa: E402
from benchgui.bench import preset  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    w = BenchWindow()
    yield w
    w.close()


def boxes(window):
    return {i.text for i in window.canvas.scene().items() if isinstance(i, Box)}


def messages(window):
    return [window.messages.item(i).text() for i in range(window.messages.count())]


def test_diagram_shows_lisns_attenuators_dc_and_rows(window):
    drawn = boxes(window)
    assert {"LISN1", "LISN5", "ATT1", "ATT3", "DC · L1"} <= drawn
    assert any(t.startswith("P2-R1") for t in drawn)


def test_connect_with_an_attenuator_adds_a_branch_and_its_relays(window):
    window.lisn_a.setCurrentText("LISN5")
    window.lisn_b.setCurrentText("LISN6")
    window.branch_att.setCurrentText("ATT4")
    window.connect_btn.click()
    assert window.cfg.branch("LISN5", "LISN6").attenuator == "ATT4"
    relays = [window.relay_list.item(i).text() for i in range(window.relay_list.count())]
    assert "K_ATT4_IN_LISN5_LISN6" in relays


def test_plugging_a_second_phase_on_the_same_group_shows_an_error_and_blocks_apply(window):
    window.phase_combos["L2"].setCurrentText("LISN3")
    assert any("short-circuit" in m for m in messages(window))
    assert not window.apply_btn.isEnabled()


def test_changing_an_attenuator_updates_the_measure_table(window):
    window.att_spins["ATT3"].setValue(30)
    row = [window.results.item(r, 0).text() for r in range(window.results.rowCount())].index("P2-R1")
    assert window.results.item(row, 5).text() == "100.0 %"


def test_ping_campaign_fills_the_measured_column(window):
    window.run_pings()
    assert all(window.results.item(r, 6).text().endswith("%") for r in range(window.results.rowCount()))


def test_scenario_draws_one_curve_per_plugged_row(window):
    series = window.run_scenario()
    assert set(series) == {"P1-R1", "P1-R2", "P1-R3", "P2-R1"}
    assert window.scenario_chart.series == series


def test_saved_config_reopens_in_verify_mode_and_cannot_be_edited(window, tmp_path):
    path = window.save_file(str(tmp_path / "bench.json"))
    window.set_config(preset("Empty"))
    window.open_file(path)
    assert window.locked and not window.connect_btn.isEnabled()
    before = window.cfg.relays()
    window._connect()                                 # ignored while read-only
    assert window.cfg.relays() == before and window.cfg.name == "bench"
