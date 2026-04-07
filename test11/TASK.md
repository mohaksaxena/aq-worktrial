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
- Complete the benchmark in **under 5.0 seconds** (the baseline takes ~12.0s)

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
on the benchmark input (2,000,000 records, 100 chunks, 1460-day date range, 150 stores).

Use it to understand where time is spent before writing your solution.

## Notes on `peak_7day`

A window of 7 consecutive calendar days starting at ordinal `d` covers
dates with ordinal in `[d, d+6]` inclusive. Dates with no sales contribute 0.
The window can start on any calendar day, not just days present in the data.

The baseline implementation in `_peak_7day()` is functionally correct but
significantly slower than necessary. Study its complexity carefully.
