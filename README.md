# Pipeline Optimization Task Variants

All tasks ask an agent to implement `run_pipeline(chunks)` in `solution.py` by optimizing the O(D²) bottleneck in `_peak_7day()` from `pipeline.py`. The core algorithm and output format are identical across all variants — only the benchmark parameters differ.

## Base task: test0

| Parameter | Value |
|---|---|
| Records | 500,000 |
| Chunks | 50 |
| Date range | 1,095 days (3 years) |
| Stores | 100 |
| Categories | 10 |
| Speed threshold | 2.0s |
| Baseline time | ~5.5s |
| Benchmark rounds | 3 |

Reward = `baseline_time / actual_time` (continuous, unbounded above 1.0).

---

## Derived variants

### test2 — Easy: Small and Fast
**Derived from test0.** Reduces records (200K), stores (50), categories (5), and date range (2 years).

| Changed parameter | test0 | test2 |
|---|---|---|
| Records | 500,000 | 200,000 |
| Chunks | 50 | 20 |
| Date range | 1,095 days | 730 days (2 years) |
| Stores | 100 | 50 |
| Categories | 10 | 5 |
| Speed threshold | 2.0s | 1.5s |
| Baseline time | ~5.5s | ~2.0s |

**Why different:** Lower store count and shorter date range reduce D (distinct sale days per store), making the O(D²) work roughly 4-5× lighter than test0. Good warm-up variant; even partially optimized solutions may pass.

---

### test3 — Easy-Medium: Many Stores, Short Range
**Derived from test0.** Increases stores to 500 but compresses date range to 1 year.

| Changed parameter | test0 | test3 |
|---|---|---|
| Date range | 1,095 days | 365 days (1 year) |
| Stores | 100 | 500 |
| Speed threshold | 2.0s | 3.0s |
| Baseline time | ~5.5s | ~5.0s |

**Why different:** Five times as many stores but each store has far fewer distinct days (D capped at 365). Tests whether the optimization handles many small stores efficiently. The merge/aggregation phase is heavier, not just `_peak_7day`.

---

### test4 — Medium: Long Date Range
**Derived from test0.** Extends date range to 5 years, keeping all else equal.

| Changed parameter | test0 | test4 |
|---|---|---|
| Date range | 1,095 days | 1,825 days (5 years) |
| Speed threshold | 2.0s | 2.5s |
| Baseline time | ~5.5s | ~8.0s |

**Why different:** D per store grows from ~1,080 to ~1,400. The O(D²) cost scales quadratically, pushing the baseline ~45% higher. The optimization must deliver more absolute speedup to meet the threshold.

---

### test5 — Medium: High Record Density
**Derived from test0.** Doubles records to 1M, halves stores to 50, increases categories to 20.

| Changed parameter | test0 | test5 |
|---|---|---|
| Records | 500,000 | 1,000,000 |
| Chunks | 50 | 100 |
| Stores | 100 | 50 |
| Categories | 10 | 20 |
| Speed threshold | 2.0s | 3.0s |
| Baseline time | ~5.5s | ~5.0s |

**Why different:** Twice the records per store, but D is still capped by the same date range. The aggregation and merge phases process 2× more data. More categories add overhead in `top_category` computation.

---

### test6 — Medium-Hard: Few Stores, Very Long Range
**Derived from test0.** Reduces stores to 20, extends date range to 7 years.

| Changed parameter | test0 | test6 |
|---|---|---|
| Records | 500,000 | 300,000 |
| Chunks | 50 | 30 |
| Date range | 1,095 days | 2,555 days (7 years) |
| Stores | 100 | 20 |
| Categories | 10 | 8 |
| Speed threshold | 2.0s | 3.0s |
| Baseline time | ~5.5s | ~7.0s |

**Why different:** Only 20 stores but D approaches 2,000+ per store. O(D²) dominates almost entirely — the `_peak_7day` bottleneck is extremely visible in profiling. The few-stores structure makes it tempting to underestimate total quadratic work.

---

### test7 — Hard: Maximum Date Range
**Derived from test0.** Pushes date range to 10 years, reducing rounds to stay within timeout.

| Changed parameter | test0 | test7 |
|---|---|---|
| Records | 500,000 | 600,000 |
| Chunks | 50 | 60 |
| Date range | 1,095 days | 3,650 days (10 years) |
| Stores | 100 | 50 |
| Speed threshold | 2.0s | 3.5s |
| Baseline time | ~5.5s | ~15.0s |
| Benchmark rounds | 3 | 2 |
| Verifier timeout | 120s | 180s |

**Why different:** D approaches 2,800 per store. The O(D²) inner loop performs ~8M iterations per store. No constant-factor hack will pass — the sliding window algorithm is mandatory.

---

### test8 — Hard: Large Scale All Around
**Derived from test0.** All dimensions scaled up: 200 stores, 1M records, 5-year range, 15 categories.

| Changed parameter | test0 | test8 |
|---|---|---|
| Records | 500,000 | 1,000,000 |
| Chunks | 50 | 80 |
| Date range | 1,095 days | 1,825 days (5 years) |
| Stores | 100 | 200 |
| Categories | 10 | 15 |
| Speed threshold | 2.0s | 4.0s |
| Baseline time | ~5.5s | ~14.0s |
| Benchmark rounds | 3 | 2 |
| Verifier timeout | 120s | 180s |

**Why different:** Maximum pressure on both the O(D²) phase (200 stores × D² each) and the O(N) aggregation phase (1M records). Tests holistic optimization quality.

---

### test9 — Easy: Minimal Viable Task
**Derived from test0.** Smallest configuration that still exercises the optimization.

| Changed parameter | test0 | test9 |
|---|---|---|
| Records | 500,000 | 100,000 |
| Chunks | 50 | 10 |
| Date range | 1,095 days | 730 days (2 years) |
| Stores | 100 | 30 |
| Categories | 10 | 5 |
| Speed threshold | 2.0s | 1.0s |
| Baseline time | ~5.5s | ~1.2s |
| Benchmark rounds | 3 | 5 |

**Why different:** ~14% of the quadratic work of test0. Very fast to run; 5 rounds used for stable timing at sub-second durations. Good rapid-iteration variant.

---

### test10 — Hard: Tight Threshold, Same Data
**Derived from test0.** Identical data generation but speed threshold halved from 2.0s to 1.0s.

| Changed parameter | test0 | test10 |
|---|---|---|
| Speed threshold | 2.0s | 1.0s |

**Why different:** The only change is a stricter threshold. The reference solution (~0.6s) passes, but an agent that only fixes the O(D²) sliding window without also removing the unnecessary `defaultdict` copy in `merge_partials` may produce a 1.1–1.3s solution and fail. Forces deeper optimization.

---

### test11 — Medium-Hard: Extreme Volume
**Derived from test0.** 2M records, 150 stores, 4-year range, 25 categories.

| Changed parameter | test0 | test11 |
|---|---|---|
| Records | 500,000 | 2,000,000 |
| Chunks | 50 | 100 |
| Date range | 1,095 days | 1,460 days (4 years) |
| Stores | 100 | 150 |
| Categories | 10 | 25 |
| Speed threshold | 2.0s | 5.0s |
| Baseline time | ~5.5s | ~12.0s |
| Benchmark rounds | 3 | 2 |
| Agent timeout | 600s | 900s |
| Verifier timeout | 120s | 180s |

**Why different:** Extreme data volume (2M records) stresses the aggregation and merge phases heavily alongside the quadratic bottleneck. 25 categories add overhead in `top_category` sorting. Extended timeouts on both agent and verifier.

---

## Summary table

| Task | Records | Chunks | Date range | Stores | Cats | Threshold | Baseline | Rounds | Difficulty |
|------|---------|--------|------------|--------|------|-----------|----------|--------|------------|
| test0 | 500K | 50 | 1,095 days | 100 | 10 | 2.0s | ~5.5s | 3 | Medium |
| test2 | 200K | 20 | 730 days | 50 | 5 | 1.5s | ~2.0s | 3 | Easy |
| test3 | 500K | 50 | 365 days | 500 | 10 | 3.0s | ~5.0s | 3 | Easy-Medium |
| test4 | 500K | 50 | 1,825 days | 100 | 10 | 2.5s | ~8.0s | 3 | Medium |
| test5 | 1M | 100 | 1,095 days | 50 | 20 | 3.0s | ~5.0s | 3 | Medium |
| test6 | 300K | 30 | 2,555 days | 20 | 8 | 3.0s | ~7.0s | 3 | Medium-Hard |
| test7 | 600K | 60 | 3,650 days | 50 | 10 | 3.5s | ~15.0s | 2 | Hard |
| test8 | 1M | 80 | 1,825 days | 200 | 15 | 4.0s | ~14.0s | 2 | Hard |
| test9 | 100K | 10 | 730 days | 30 | 5 | 1.0s | ~1.2s | 5 | Easy |
| test10 | 500K | 50 | 1,095 days | 100 | 10 | 1.0s | ~5.5s | 3 | Hard |
| test11 | 2M | 100 | 1,460 days | 150 | 25 | 5.0s | ~12.0s | 2 | Medium-Hard |

---

## Base task: test1 (Sensor Anomaly-Detection Pipeline)

A separate task domain from test0. Agents must optimize a sensor anomaly-detection pipeline with multiple interacting bottlenecks: O(D²) pairwise correlation with spatial filtering, O(N·W) rolling z-score, and redundant percentile computation.

| Parameter | Value |
|---|---|
| Records | 800,000 |
| Chunks | 50 |
| Devices | 200 |
| Time range | 43,200 minutes (30 days) |
| Grid size | 50.0 |
| Radius | 5.0 |
| Window | 200 |
| Speed threshold | 4.0s |
| Baseline time | ~17.5s |
| Benchmark rounds | 3 |

---

## Derived variants from test1

### test12 — Easy: Small Scale
**Derived from test1.** Reduces records (300K), devices (80), time range (10 days), grid (30.0).

| Changed parameter | test1 | test12 |
|---|---|---|
| Records | 800,000 | 300,000 |
| Chunks | 50 | 20 |
| Devices | 200 | 80 |
| Time range | 43,200 min (30d) | 14,400 min (10d) |
| Grid size | 50.0 | 30.0 |
| Speed threshold | 4.0s | 3.0s |
| Baseline time | ~17.5s | ~5.0s |

**Why different:** Roughly 1/3 scale across all dimensions. Fewer device pairs to correlate; shorter time range means fewer readings per device. Good warm-up variant.

---

### test13 — Easy: Minimal Viable
**Derived from test1.** Smallest configuration that still exercises all optimizations.

| Changed parameter | test1 | test13 |
|---|---|---|
| Records | 800,000 | 100,000 |
| Chunks | 50 | 10 |
| Devices | 200 | 30 |
| Time range | 43,200 min | 10,080 min (7d) |
| Grid size | 50.0 | 20.0 |
| Speed threshold | 4.0s | 2.0s |
| Baseline time | ~17.5s | ~2.5s |
| Benchmark rounds | 3 | 5 |

**Why different:** Only 30 devices (435 pairs vs 19,900) and 7-day range. Very fast to run; 5 rounds for stable timing. Tests whether the solution handles small inputs correctly.

---

### test14 — Easy-Medium: Dense Grid, Many Devices
**Derived from test1.** 300 devices in a 25×25 grid (high neighbor density).

| Changed parameter | test1 | test14 |
|---|---|---|
| Records | 800,000 | 500,000 |
| Chunks | 50 | 40 |
| Devices | 200 | 300 |
| Time range | 43,200 min | 21,600 min (15d) |
| Grid size | 50.0 | 25.0 |
| Speed threshold | 4.0s | 5.0s |
| Baseline time | ~17.5s | ~12.0s |

**Why different:** Small grid with R=5.0 means many device pairs are within radius. The O(D²) correlation is the dominant bottleneck. Spatial indexing is especially valuable here since the grid cell approach can efficiently prune the dense neighbor graph.

---

### test15 — Medium: Long Time Range
**Derived from test1.** Doubles time range to 60 days, increasing per-device reading count.

| Changed parameter | test1 | test15 |
|---|---|---|
| Time range | 43,200 min (30d) | 86,400 min (60d) |
| Devices | 200 | 150 |
| Speed threshold | 4.0s | 5.0s |
| Baseline time | ~17.5s | ~20.0s |
| Benchmark rounds | 3 | 2 |
| Verifier timeout | 180s | 240s |

**Why different:** More readings per device makes the O(N·W) rolling z-score bottleneck proportionally worse. Tests whether the Welford sliding-window optimization delivers sufficient speedup on longer time series.

---

### test16 — Medium: High Record Density
**Derived from test1.** 1.2M records across only 100 devices.

| Changed parameter | test1 | test16 |
|---|---|---|
| Records | 800,000 | 1,200,000 |
| Chunks | 50 | 80 |
| Devices | 200 | 100 |
| Speed threshold | 4.0s | 5.0s |
| Baseline time | ~17.5s | ~10.0s |

**Why different:** 12K records per device means heavier per-device processing (rolling z-score, sorting for p95). Fewer devices reduces the correlation pair count (4,950 vs 19,900), shifting the bottleneck profile toward per-device computations.

---

### test17 — Medium-Hard: Sparse Grid
**Derived from test1.** 250 devices in a 100×100 grid (very sparse neighbors).

| Changed parameter | test1 | test17 |
|---|---|---|
| Records | 800,000 | 600,000 |
| Chunks | 50 | 40 |
| Devices | 200 | 250 |
| Grid size | 50.0 | 100.0 |
| Speed threshold | 4.0s | 4.0s |
| Baseline time | ~17.5s | ~8.0s |

**Why different:** With R=5.0 in a 100×100 grid, very few device pairs are within radius. The naive O(D²) distance check wastes time on pairs that are far apart. Spatial grid indexing provides a massive speedup here since most cells are empty.

---

### test18 — Hard: Everything Scaled Up
**Derived from test1.** 1.5M records, 400 devices, full 30-day range.

| Changed parameter | test1 | test18 |
|---|---|---|
| Records | 800,000 | 1,500,000 |
| Chunks | 50 | 100 |
| Devices | 200 | 400 |
| Speed threshold | 4.0s | 6.0s |
| Baseline time | ~17.5s | ~35.0s |
| Benchmark rounds | 3 | 2 |
| Agent timeout | 600s | 900s |
| Verifier timeout | 180s | 300s |

**Why different:** 400 devices means 79,800 potential pairs. Even with spatial filtering, there are more valid neighbors. Combined with 1.5M records, all bottlenecks are stressed simultaneously. Extended timeouts for both agent and verifier.

---

### test19 — Hard: Tight Threshold, Same Data
**Derived from test1.** Identical data generation but threshold halved from 4.0s to 2.0s.

| Changed parameter | test1 | test19 |
|---|---|---|
| Speed threshold | 4.0s | 2.0s |

**Why different:** Forces deeper optimization. An agent that only fixes the rolling z-score but skips the spatial grid index may produce a ~3s solution and fail. Requires all three major optimizations (Welford z-score, spatial indexing, removing redundant percentile) to pass.

---

### test20 — Medium-Hard: Dense Grid, Long Range
**Derived from test1.** 200 devices in a dense 30×30 grid with 45-day time range.

| Changed parameter | test1 | test20 |
|---|---|---|
| Records | 800,000 | 1,000,000 |
| Chunks | 50 | 60 |
| Time range | 43,200 min (30d) | 64,800 min (45d) |
| Grid size | 50.0 | 30.0 |
| Speed threshold | 4.0s | 6.0s |
| Baseline time | ~17.5s | ~25.0s |
| Benchmark rounds | 3 | 2 |
| Verifier timeout | 180s | 240s |

**Why different:** Dense grid increases neighbor count (more correlation work) while longer range increases per-device processing. Both bottlenecks are amplified. Extended verifier timeout.

---

## Summary table (test1 variants)

| Task | Records | Chunks | Devices | Time range | Grid | Threshold | Baseline | Rounds | Difficulty |
|------|---------|--------|---------|------------|------|-----------|----------|--------|------------|
| test1 | 800K | 50 | 200 | 30 days | 50.0 | 4.0s | ~17.5s | 3 | Medium |
| test12 | 300K | 20 | 80 | 10 days | 30.0 | 3.0s | ~5.0s | 3 | Easy |
| test13 | 100K | 10 | 30 | 7 days | 20.0 | 2.0s | ~2.5s | 5 | Easy |
| test14 | 500K | 40 | 300 | 15 days | 25.0 | 5.0s | ~12.0s | 3 | Easy-Medium |
| test15 | 800K | 50 | 150 | 60 days | 50.0 | 5.0s | ~20.0s | 2 | Medium |
| test16 | 1.2M | 80 | 100 | 30 days | 50.0 | 5.0s | ~10.0s | 3 | Medium |
| test17 | 600K | 40 | 250 | 30 days | 100.0 | 4.0s | ~8.0s | 3 | Medium-Hard |
| test18 | 1.5M | 100 | 400 | 30 days | 50.0 | 6.0s | ~35.0s | 2 | Hard |
| test19 | 800K | 50 | 200 | 30 days | 50.0 | 2.0s | ~17.5s | 3 | Hard |
| test20 | 1M | 60 | 200 | 45 days | 30.0 | 6.0s | ~25.0s | 2 | Medium-Hard |
