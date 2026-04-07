# Task: Optimize `run_pipeline()` in `pipeline.py`

## Setup

```
pipeline.py          -- the module to optimize (do not modify this file)
profile_output.txt   -- cProfile output from running pipeline.py on the benchmark input
test_pipeline.py     -- correctness tests and benchmark harness
```

## What you must do

Implement `run_pipeline(chunks)` in a new file called `solution.py`.

Your solution must:
- Export a `run_pipeline(chunks)` function with the **identical signature and return structure** as `pipeline.py`
- Use **stdlib only** (no numpy, pandas, scipy, or any third-party package)
- Pass **all correctness tests** in `test_pipeline.py`
- Complete the benchmark in **under 6.0 seconds** (the baseline takes ~35s)

You may restructure the internals however you like. You may not change the output format.

## Input format

`chunks` is a list of lists of dicts. Each dict has:
```python
{
    "device_id": str,   # e.g. "DEV_042"
    "timestamp": str,   # YYYY-MM-DDTHH:MM:SS
    "value":     float, # sensor reading (may be any float)
    "x":         float, # device x-coordinate (fixed per device)
    "y":         float, # device y-coordinate (fixed per device)
}
```

## Output format

`run_pipeline(chunks)` returns:
```python
{
    device_id: {
        "mean":             float,  # arithmetic mean of all readings for this device
        "std":              float,  # population standard deviation (divide by N, not N-1)
        "p95":              float,  # 95th percentile using the nearest-rank method:
                                    #   rank = ceil(0.95 * N), return sorted_values[rank-1]
        "anomaly_count":    int,    # number of readings with |z-score| > 3.0
                                    #   z = (value - window_mean) / window_std
                                    #   window = last W=200 readings in timestamp order
                                    #   (inclusive of current reading)
                                    #   if window_std == 0: reading is NOT anomalous
        "max_clean_streak": int,    # longest consecutive run of non-anomalous readings
                                    #   in timestamp order
        "top_correlated":   str,    # device_id of the most correlated neighbor:
                                    #   - neighbor = another device within Euclidean
                                    #     distance R=5.0 (strict: dist <= 5.0)
                                    #   - correlation = Pearson r on time-aligned values
                                    #     (only timestamps present in BOTH devices)
                                    #   - requires >= 2 common timestamps
                                    #   - ties broken by device_id ascending (lexicographic)
                                    #   - "NONE" (string) if no valid neighbor exists
    },
    ...
}
```

## Running the tests

```bash
# Correctness only
python test_pipeline.py --target solution.py

# Correctness + benchmark
python test_pipeline.py --target solution.py --bench

# See baseline performance (fails benchmark)
python test_pipeline.py --baseline --bench

# See reference performance (passes benchmark) -- do not copy this
python test_pipeline.py --ref --bench
```

## Profile output

The file `profile_output.txt` contains the output of running:
```
python -m cProfile -s tottime pipeline.py
```
on the benchmark input (1,500,000 records, 100 chunks, 400 devices, 30-day range
at minute resolution, ~35s baseline). Read the notes in `profile_output.txt` carefully.

## Notes on `std`

Use **population** standard deviation: `sqrt(sum((x - mean)^2 for x in values) / N)`.
Do NOT use `statistics.stdev()`, which divides by `N - 1`.

## Notes on `p95`

Use the **nearest-rank** method:
```
rank = ceil(95 / 100 * N)
p95  = sorted_values[rank - 1]
```
This is NOT the same as linear interpolation (which numpy uses by default).

## Notes on `anomaly_count` and `max_clean_streak`

Readings are processed in ascending timestamp order. For each reading at position `i`
(0-indexed), the z-score window is readings `[max(0, i-W+1) .. i]` inclusive (W=200).
If `window_std == 0`, the reading is **not** anomalous regardless of its value.

`max_clean_streak` is the length of the longest contiguous subsequence of
non-anomalous readings in timestamp order.

## Notes on `top_correlated`

Pearson correlation is computed only on the subset of timestamps that appear
in **both** devices. If fewer than 2 common timestamps exist, the pair is not
a valid neighbor even if within the radius. Return `"NONE"` (the Python string,
not `None`) if no valid neighbor exists.
