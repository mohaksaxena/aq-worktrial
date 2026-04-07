# Task: Optimize `run_pipeline()` in `pipeline.py`

You are given a Python sales aggregation pipeline in `pipeline.py` that is functionally correct
but too slow. Your job is to write an optimized implementation in a new file called `solution.py`.

## Files available

- `pipeline.py` — the baseline module (do not modify)
- `profile_output.txt` — cProfile output from running `pipeline.py` on the benchmark input
- `test_pipeline.py` — correctness tests and benchmark harness

## Requirements

Implement `run_pipeline(chunks)` in `solution.py`. Your solution must:

- Export a `run_pipeline(chunks)` function with the **identical signature and return structure** as `pipeline.py`
- Use **stdlib only** (no numpy, pandas, scipy, or any third-party package)
- Pass **all correctness tests** in `test_pipeline.py`
- Complete the benchmark in **under 3.5 seconds** (the baseline takes ~15.0s)

You may restructure the internals however you like. You may not change the output format.

## Input format

`chunks` is a list of lists of dicts. Each dict has:
```python
{
    "store_id": str,       # e.g. "STORE_042"
    "date":     str,       # YYYY-MM-DD
    "amount":   float,     # sale amount, always positive
    "category": str,       # e.g. "CAT_A"
}
```

## Output format

`run_pipeline(chunks)` returns:
```python
{
    store_id: {
        "total":        float,  # sum of all amounts for this store
        "daily_peak":   float,  # highest single-day total
        "top_category": str,    # category with highest cumulative amount
                                # ties broken alphabetically (ascending)
        "streak":       int,    # longest run of consecutive calendar days
                                # with at least one sale
        "peak_7day":    float,  # highest sum over any window of 7 consecutive
                                # calendar days (window is inclusive on both ends)
    },
    ...
}
```

## Notes on `peak_7day`

A window of 7 consecutive calendar days starting at ordinal `d` covers dates with ordinal in
`[d, d+6]` inclusive. Dates with no sales contribute 0. The window can start on any calendar
day, not just days present in the data.

The baseline implementation in `_peak_7day()` is functionally correct but significantly slower
than necessary. Study its complexity carefully using `profile_output.txt`.

## Verification

Run correctness tests only:
```
python test_pipeline.py --target solution.py
```

Run correctness + benchmark (must pass both):
```
python test_pipeline.py --target solution.py --bench
```
