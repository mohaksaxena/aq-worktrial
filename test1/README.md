# test1: Sensor Anomaly Detection Pipeline Optimization

**Difficulty**: Hard — requires identifying and fixing multiple interacting bottlenecks.

## What the task asks

Optimize a Python sensor anomaly-detection pipeline (`pipeline.py`) from ~38 seconds to under 4.0 seconds on 800,000 records across 200 devices. Write the optimized version in `solution.py` using stdlib only.

## Real bottleneck structure (from actual cProfile output)

| Bottleneck | Root cause | Fix |
|---|---|---|
| `_rolling_zscore_anomalies` (~30s, 80% of runtime) | O(N·W): recomputes `sum()` over up to W=200 values for each of N=4000 readings per device | Running window sum + sum-of-squares, recomputed periodically for float stability |
| `_parse_ts` (4.6M calls) | `_compute_correlations` rebuilds `{ts: value}` dicts from raw `(str, float)` tuples on every device pair | Pre-build ts dicts once per device in `finalize()`, pass to correlation |
| `_compute_correlations` (~2.6s) | O(D²) pair enumeration even though only ~576/19900 pairs are within radius | Spatial grid index reduces enumeration to O(D·k) |

The dominant fix is the rolling z-score. A model that spots the O(N·W) pattern and applies a naive running sum passes the benchmark. The correctness trap is numerical stability: the `E[X²] - E[X]²` variance formula loses precision for values clustered near a large mean. Periodic recomputation from scratch bounds the error.

## Why it is hard for frontier models

1. **Misleading profile structure** — `<genexpr>` and `builtins.sum` top the profile rather than a named function. Models must trace these back to `_rolling_zscore_anomalies` by reading line numbers. The function itself only appears at position 5 with 1.1s `tottime` (the generator expressions it spawns hold the bulk of the time).

2. **Numerical stability trap** — naive sliding window (`running_sum2 -= old**2; running_sum2 += new**2`) accumulates floating-point error and fails the randomized correctness tests for devices with values near large means and small variance.

3. **Hidden redundant `_parse_ts` calls** — `_compute_correlations` calls `_parse_ts` on every reading for every pair it evaluates, rebuilding dicts from scratch. With 576 neighbor pairs and ~4000 readings each, this is ~2.3M redundant parses. Pre-building once per device is an easy win but requires noticing the 4.6M call count vs. 800K records.

## Correctness traps

- `std`: **population** formula (÷N), not sample (÷N-1); `statistics.stdev` is wrong
- `p95`: **nearest-rank** method (`rank = ceil(0.95·N)`), not linear interpolation
- `top_correlated`: requires ≥2 **common** timestamps; return string `"NONE"` not `None`
- Tie-breaking: lexicographically smallest `device_id` when correlations are equal
- `std=0` in window: reading is **not** anomalous (no division by zero)
- Rolling z-score variance: naive `E[X²]-E[X]²` catastrophically cancels for e.g. values ≈ 10000 with σ ≈ 1

## Benchmark

| Target | Time | Passes? |
|--------|------|---------|
| Baseline (`pipeline.py`) | ~38s | No |
| Rolling z-score fix only | ~8s | Yes (if numerically stable) |
| + Pre-build ts dicts | ~5s | Yes |
| + Spatial grid index | ~3s | Yes (strong) |

Reward scales continuously: `min(1.0, 17.0 / best_time / 8.5)`. Full reward near ~2s.
