# Test cases: Smart Metering over PLC

*Example test cases written for this repository. The ones marked 🤖 are automated in `tests/acceptance`.*

| ID | Title | Preconditions | Steps | Expected result | Risk | Prio |
|---|---|---|---|---|---|---|
| SM-01 🤖 | Full collection on a quiet grid | 50 meters, grid 40 m, no noise | Run a campaign | 100 % collected; every meter accounted for | R1, R3 | P1 |
| SM-02 🤖 | Collection fits its time slot | As SM-01 | Run a campaign | Duration < 20 s for 50 meters | R7 | P2 |
| SM-03 🤖 | One day of campaigns | As SM-01 | 96 campaigns, every 15 min | Stored index never decreases; no damaged reading stored | R2, R5 | P1 |
| SM-04 🤖 | Noise sweep | As SM-01 | Inject 0 / 10 / 15 / 18 dB, run a campaign at each level | Success ≥ 100 / 95 / 93 / 70 %; every meter accounted for | R1, R3 | P1 |
| SM-05 🤖 | No silent loss under extreme noise | As SM-01 | Inject 20 / 25 / 30 dB | Every meter is collected, failed or unreachable: none missing | R3 | P1 |
| SM-06 🤖 | Damaged frames never stored | 18 dB noise | 10 campaigns | CRC rejections > 0 are possible; stored readings all valid | R2 | P1 |
| SM-07 🤖 | Local noise stays local | Grid; 25 dB near one meter | Run a campaign | ≥ 95 % of the grid still collected | R1 | P2 |
| SM-08 🤖 | Mesh heals when a relay goes off | Grid, 15 dB | Remove a relay meter | Its dependents re-route without it and stay reachable | R4 | P1 |
| SM-09 🤖 | Multi-hop on a long line | 6 meters, 60 m apart, 15 dB | Check the far meter's route | ≥ 3 hops | R4 | P2 |
| SM-10 🤖 | Hop limit reported | 10 meters in a line, max 4 hops | Run a campaign | The far meter is in the *unreachable* list | R8 | P3 |
| SM-11 🤖 | Moved meter gets a new route | Grid | Move a far meter next to the concentrator | Direct route (1 hop) | R4 | P3 |
| SM-12 🤖 | CRC catches a flipped bit | A collected reading | Offer it with one bit flipped | Refused | R2 | P1 |
| SM-13 🤖 | Index going down is refused | A collected reading | Offer a lower index | Refused and logged as an anomaly | R5 | P2 |
| SM-14 🤖 | Duplicate frame stored once | A collected reading | Offer it again | Acknowledged, stored once | R6 | P2 |
| SM-15 | Firmware update over PLC under noise | Grid, 15 dB | Push an update to 10 meters | Each meter reports the new version or a clear failure; no meter left half-updated | – | P1 |
| SM-16 | Concentrator restart during a campaign | Campaign running | Restart the concentrator | The campaign resumes or is re-run; no reading is stored twice | R6 | P2 |

SM-15 and SM-16 are written but not automated: the simulator does not model firmware updates or restarts yet.
