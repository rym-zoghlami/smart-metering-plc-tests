# Smart Metering & PLC Network Tests

[![Smart Metering tests](https://github.com/rym-zoghlami/smart-metering-plc-tests/actions/workflows/tests.yml/badge.svg)](https://github.com/rym-zoghlami/smart-metering-plc-tests/actions/workflows/tests.yml)
![Robot Framework](https://img.shields.io/badge/Robot%20Framework-7-000000?logo=robotframework&logoColor=white)
![Pytest](https://img.shields.io/badge/Pytest-8-0A9EDC?logo=pytest&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Qt](https://img.shields.io/badge/GUI-PySide6%20(Qt)-41CD52?logo=qt&logoColor=white)
![Domain](https://img.shields.io/badge/domain-Energy%20%C2%B7%20Smart%20Metering%20%C2%B7%20PLC-0f9d9a)

I worked for two years on the validation of **Smart Metering solutions and power-line communication (PLC) networks** in the energy sector. That work is confidential, so this repository recreates the domain from scratch to show **how I test it**:

- a small, deterministic **simulator** (`plcsim/`): smart meters, a noisy multi-hop PLC mesh, and a data concentrator;
- **bench-style acceptance tests** in Robot Framework: *inject noise*, *remove a relay meter*, *run a collection campaign*;
- a **PLC lab bench configurator** (Python + Qt): wire LISNs and attenuators, plug the DC phases and meter rows, inject noise, check the rules, ping, replay attenuation scenarios;
- **unit tests** in Pytest, including headless GUI tests;
- a **mutation check** that proves the tests catch broken safety rules;
- the **QA documents**: strategy, test cases and bench results.

> ⚠️ The simulator is my own simplified model, written for this portfolio. It is not a physical PLC model and contains no code, data or specification from any employer.

## The system

```
 Smart meters ──── PLC mesh (multi-hop, noise, hop limit) ────► Data concentrator
 energy index      link quality = f(distance, noise in dB)       polling + retries per hop
 CRC on frames     routes by expected transmissions (ETX)        CRC check, duplicates,
                   re-routing on topology change                 index-going-down check
```

## PLC lab bench configurator (GUI)

![PLC lab bench configurator](docs/img/bench-gui.png)

On a PLC performance lab, field distances are reproduced on a table: **LISNs** carry the signal, **programmable attenuators** between them reproduce line losses (each attenuator crossed = one more **PLC level**), and **relays** decide what is wired to what. Re-cabling all that by hand is slow and hard to check. This desktop app does it from the screen:

- **Wiring:** connect two LISNs (click them on the diagram), directly or through an attenuator: bus, star or custom topologies
- **Attenuators:** set each one in dB; the diagram shows the PLC levels it creates
- **Plugs:** put each **phase of the data concentrator (DC)** and each **row of meters** on a LISN
- **Noise:** inject white, narrowband or impulsive noise on any LISN; it is attenuated on its way like the signal
- **Checks:** wiring rules shown live: two DC phases wired together (**short-circuit risk**), attenuator out of range, row not fed by the DC, wiring loop…; the config cannot be applied while an error is open
- **Relays:** the exact list of relays to close for the configuration
- **Measure:** SNR and expected packet error rate (PER) per row, a **ping campaign** that measures it, and the **PER-vs-SNR curve**
- **Scenario:** attenuation steps (value + duration) to replay sudden loss changes, plotted as PER over time
- **Save / open** a configuration (JSON); an opened file starts in **verify mode** (read-only), so it is checked before anyone changes it

![Attenuation scenario](docs/img/bench-scenario.png)

The logic lives in `benchgui/bench.py` with **no Qt in it**, so every rule is unit-tested; the window (`benchgui/app.py`) is tested headless in CI. Run it with `python -m benchgui`.

**Background:** my final-year engineering internship was this kind of tool: a desktop app (Python/Qt) to change PLC bench topology dynamically through relays and programmable attenuators, and to inject noise on Smart Metering performance test platforms. This is a **from-scratch rebuild** on a generic model with illustrative values; it contains no code, data or hardware details from that internship.

## What is tested

| Suite | What it proves |
|---|---|
| `01_nominal_collection` | 100 % collection on a quiet grid · the campaign fits its **time budget** · **96 campaigns (24 h)** without an index going down or a damaged reading stored |
| `02_noise_injection` | **Noise sweep** 0 → 18 dB with success thresholds · up to 30 dB, every meter is still accounted for (**no silent loss**) · damaged frames never stored · local noise stays local |
| `03_topology_changes` | The mesh **heals** when a relay meter disappears · long lines use **multi-hop** routes · a meter beyond the **hop limit** is reported unreachable · a moved meter gets a new route |
| `04_data_integrity` | **CRC** rejects a flipped bit · an **energy index going down** is refused and flagged · a **duplicate** frame is stored once |
| `tests/unit` (Pytest) | CRC, energy register, link model, range, routing, hop limit, determinism, concentrator rules |
| `tests/unit` – bench configurator | wiring rules (short-circuit between phases, attenuator on two branches, loop, out of range, unfed row) · PLC level = attenuators crossed · lowest-loss path · noise and impulsive bursts · relays follow the wiring · save/load round trip · ping campaign matches expected PER · scenario restores the bench · PER back to clean once the noise stops · headless window tests (connect, error blocks apply, verify mode) |

**Last run: 15 Robot tests (20 scenarios with the data-driven ones) + 46 Pytest tests (15 simulator, 31 bench configurator), all passing · 3/3 mutants killed.**

### Example: a bench test in Robot Framework
```robotframework
Meters Re-Route When Their Relay Disappears
    Set Up Grid Of Meters    count=50    spacing_m=40
    Inject Noise    15
    ${relay}=          Find A Relay Meter
    ${dependents}=     Meters Routed Through    ${relay}
    Remove Meter    ${relay}
    FOR    ${meter}    IN    @{dependents}
        Route Of Meter Should Not Use    ${meter}    ${relay}
        Meter Should Be Reachable        ${meter}
    END
```

### Bench results (20 seeds per noise level)

| Noise | Min success | Avg success | Max duration |
|---|---|---|---|
| 0 dB  | 100 % | 100 %  | 15.7 s |
| 10 dB | 96 %  | 98.8 % | 19.2 s |
| 15 dB | 94 %  | 97.8 % | 25.1 s |
| 18 dB | 72 %  | 82.7 % | 31.9 s |

The test thresholds come from these measurements, not from guesses. → [docs/bench-results.md](docs/bench-results.md)

### Mutation check: do the tests really test?

| Mutant (safety rule removed on purpose) | Result |
|---|---|
| No CRC / duplicate / index-decrease check | ✅ killed, 3 tests fail |
| Hop limit ignored | ✅ killed, 1 test fails |
| Unreachable meters hidden from the report | ✅ killed, 2 tests fail |

## QA documents
- [Test strategy](docs/test-strategy.md): risks ranked by field impact (wrong bills, silent loss, mesh not healing…)
- [Test cases](docs/test-cases.md): 16 cases, 14 automated
- [Bench results](docs/bench-results.md)

## Run it
```bash
python -m venv .venv
.venv/Scripts/activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-gui.txt   # optional: the desktop GUI (PySide6)

pytest -q                                              # unit tests
robot --pythonpath . --outputdir results tests/acceptance   # bench tests → results/report.html
robot --pythonpath . --include noise --outputdir results tests/acceptance
python tests/mutation_check.py                         # break the code, expect failures
python -m benchgui                                     # open the bench configurator
```

## Project structure
```
plcsim/                    the simulator: meter.py · network.py · concentrator.py
benchgui/                  bench configurator: bench.py (model + rules, no Qt) · app.py (PySide6 window)
tests/
  unit/                    Pytest
  acceptance/              Robot suites 01–04
    resources/PlcBench.py  bench keywords (Set Up Grid, Inject Noise, Remove Meter…)
  mutation_check.py
docs/                      strategy · test cases · bench results
```

---
Part of my [QA portfolio](https://rym-zoghlami.github.io/qa-portfolio/) · Rim Zoghlami, QA Engineer
