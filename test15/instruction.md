# Task: Optimize `run_pipeline()` in `pipeline.py`

You are given a Python sensor anomaly-detection pipeline in `pipeline.py` that is
functionally correct but too slow. Your job is to write an optimized implementation
in a new file called `solution.py`.

## Files available

- `pipeline.py` — the baseline module (do not modify)
- `profile_output.txt` — cProfile output from running `pipeline.py` on the benchmark input
- `test_pipeline.py` — correctness tests and benchmark harness

## Requirements

Implement `run_pipeline(chunks)` in `solution.py`. Your solution must:

- Export a `run_pipeline(chunks)` function with the **identical signature and return structure** as `pipeline.py`
- Use **stdlib only** (no numpy, pandas, scipy, or any third-party package)
- Pass **all correctness tests** in `test_pipeline.py`
- Complete the benchmark in **under 5.0 seconds** (the baseline takes ~20s)

You may restructure the internals however you like. You may not change the output format.

## Input format

`chunks` is a list of lists of dicts. Each dict has:
```python
{
    "device_id": str,   # e.g. "DEV_042"
    "timestamp": str,   # YYYY-MM-DDTHH:MM:SS
    "value":     float, # sensor reading
    "x":         float, # device x-coordinate (fixed per device)
    "y":         float, # device y-coordinate (fixed per device)
}
```

## Output format

`run_pipeline(chunks)` returns:
```python
{
    device_id: {
        "mean":             float,  # arithmetic mean of all readings
        "std":              float,  # population std dev (divide by N, not N-1)
        "p95":              float,  # 95th percentile, nearest-rank method
        "anomaly_count":    int,    # readings with |z-score| > 3.0
                                    #   rolling window W=200, timestamp order
                                    #   if std==0 in window: not anomalous
        "max_clean_streak": int,    # longest run of non-anomalous readings
        "top_correlated":   str,    # device_id of most correlated neighbor
                                    #   within Euclidean distance R=5.0
                                    #   Pearson r on time-aligned readings only
                                    #   requires >= 2 common timestamps
                                    #   ties: lexicographically smallest device_id
                                    #   "NONE" if no valid neighbor
    },
    ...
}
```

## Key spec details

- **std**: population formula (`/ N`), not sample (`/ N-1`)
- **p95**: nearest-rank -- `rank = ceil(0.95 * N)`, return `sorted[rank-1]`
- **z-score window**: last W=200 readings in timestamp order (inclusive)
- **top_correlated**: only timestamps in BOTH devices count; `"NONE"` (string) if none

## Verification

Run correctness tests only:
```
python test_pipeline.py --target solution.py
```

Run correctness + benchmark (must pass both):
```
python test_pipeline.py --target solution.py --bench
```
