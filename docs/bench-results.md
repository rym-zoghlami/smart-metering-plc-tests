# Bench results: success rate vs noise

Measured on this simulator: 50 meters on a 40 m grid, one campaign per run, **20 different random seeds** per noise level.

| Noise (dB) | Min success | Average success | Max campaign duration | Every meter accounted for |
|---|---|---|---|---|
| 0  | 100 % | 100 %  | 15.7 s | ✅ |
| 10 | 96 %  | 98.8 % | 19.2 s | ✅ |
| 15 | 94 %  | 97.8 % | 25.1 s | ✅ |
| 18 | 72 %  | 82.7 % | 31.9 s | ✅ |

What the numbers show:
- Up to 15 dB the mesh compensates with **longer routes and retries**. Success stays above 94 %, but the campaign takes **60 % longer**. In the field, that is the first sign of trouble: the time budget breaks before data is lost.
- Between 15 and 18 dB the network falls off a cliff (−15 points), and from 20 dB some meters have **no route at all**.
- At every level, every meter ends up in exactly one bucket: collected, failed or unreachable. Nothing is lost silently.

The acceptance thresholds (100 / 95 / 93 / 70 %) are these minimums minus a margin.
