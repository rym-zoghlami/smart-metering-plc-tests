# Test strategy: Smart Metering over a PLC network

*An example strategy written for this repository. It shows how I approach the domain and does not describe any employer's product.*

## 1. System under test
```
 Smart meters  ──PLC mesh (multi-hop, noisy)──►  Data concentrator  ──►  Head-end / billing
 (energy index,          (topology changes,            (polling, retries,
  CRC-protected frames)   relays, hop limit)            CRC, plausibility checks)
```

## 2. What can go wrong, and what it costs

| # | Risk | Field impact | Likelihood | Priority |
|---|---|---|---|---|
| R1 | Readings lost when the line is noisy | Estimated bills, complaints, site visits | High | P1 |
| R2 | A damaged frame is accepted as a valid reading | **Wrong bill** | Medium | P1 |
| R3 | A meter silently disappears from the report | Nobody knows it is not read until billing | Medium | P1 |
| R4 | The mesh does not heal when a relay meter goes off | A whole street stops reporting | Medium | P1 |
| R5 | The energy index goes backwards (reset, swap, replay) | Negative consumption, wrong bill | Low | P2 |
| R6 | Duplicate frames after retries are counted twice | Double consumption | Medium | P2 |
| R7 | A collection campaign takes longer than its time slot | Campaigns overlap, data is late | Medium | P2 |
| R8 | Meters beyond the hop limit are not identified | Endless retries, no action from the field team | Low | P3 |

## 3. Test levels

| Level | Tool | Scope |
|---|---|---|
| Unit | Pytest | CRC, register, link model, routing rules, concentrator acceptance rules |
| Bench / acceptance | Robot Framework + a bench library | Campaigns under controlled noise and topology, the way a lab bench is driven |
| Robustness | Robot, data-driven | Noise sweep, local noise, relay removal, meter moves, long lines |
| Performance | Robot | Campaign duration against a time budget |
| Test quality | Mutation check | Break a safety rule on purpose: the suite must fail |

## 4. Test design techniques
- **Equivalence classes and boundaries** on noise: quiet (0 dB), moderate (10–15 dB), heavy (18–20 dB), extreme (25–30 dB).
- **State transitions** on the mesh: meter added → routed → relay lost → re-routed / unreachable.
- **Invariants that must hold in every condition:** every meter is accounted for; nothing damaged is stored; the index never goes down.
- **Long-run test:** 96 campaigns, one day at 15-minute intervals, to catch drift.

## 5. Test data and environment
- A deterministic simulator (fixed seed), so every failure can be reproduced exactly.
- Thresholds come from **measurements over 20 seeds** (minimum observed, minus a margin), not from guesses.

## 6. Entry and exit criteria
- **Entry:** the build installs, unit tests are green, and the bench can be set up.
- **Exit:** all P1 risks covered and green; no invariant broken at any noise level; the mutation check kills every mutant.

## 7. Reporting
For each campaign: collected / failed / unreachable, frames rejected by CRC, and duration.
The Robot report keeps the full log of every campaign as evidence.
