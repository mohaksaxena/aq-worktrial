"""
pipeline.py -- sales aggregation pipeline

Processes sales records pre-split into chunks (each chunk is a list of dicts).

Public API: run_pipeline(chunks) -> dict

Constraints for your solution (solution.py):
  - stdlib only
  - run_pipeline(chunks) signature must not change
  - Output dict structure must be identical
  - Must pass all tests in test_pipeline.py
"""

from collections import defaultdict


def aggregate_chunk(records):
    """
    Accumulate per-store, per-day and per-category totals from one chunk.

    Returns:
        {store_id: {"by_day": {date_str: float}, "by_cat": {cat: float}}}
    """
    partial = {}
    for r in records:
        sid = r["store_id"]
        if sid not in partial:
            partial[sid] = {
                "by_day": defaultdict(float),
                "by_cat": defaultdict(float),
            }
        partial[sid]["by_day"][r["date"]]     += r["amount"]
        partial[sid]["by_cat"][r["category"]] += r["amount"]
    return partial


def merge_partials(accumulated, new_partial):
    """
    Merge new_partial into accumulated.

    Note: creates new dicts for new stores rather than aliasing,
    to avoid mutation bugs across chunks.
    """
    for sid, nd in new_partial.items():
        if sid not in accumulated:
            # RED HERRING: copies the entire defaultdict unnecessarily.
            # Costs ~15% overhead but looks like defensive coding.
            accumulated[sid] = {
                "by_day": defaultdict(float, dict(nd["by_day"])),
                "by_cat": defaultdict(float, dict(nd["by_cat"])),
            }
        else:
            acc = accumulated[sid]
            for d, amt in nd["by_day"].items():
                acc["by_day"][d] += amt
            for cat, amt in nd["by_cat"].items():
                acc["by_cat"][cat] += amt
    return accumulated


def _to_ordinal(s):
    """Convert a YYYY-MM-DD string to a Rata Die day ordinal."""
    y, m, d = int(s[:4]), int(s[5:7]), int(s[8:])
    m = (m + 9) % 12
    y = y - m // 10
    return 365*y + y//4 - y//100 + y//400 + (m*306 + 5)//10 + d - 1


def _peak_7day(day_totals):
    """
    Return the maximum sum of daily totals over any window of
    7 consecutive CALENDAR days (i.e., any d such that all sale
    dates in [d, d+6] are included).

    Dates not present in day_totals contribute 0 to the window sum.

    This implementation is O(D^2) where D is the number of distinct
    sale days for this store.
    """
    if not day_totals:
        return 0.0

    # Build sorted list of (ordinal, daily_total)
    day_list = sorted(
        (_to_ordinal(d), amt) for d, amt in day_totals.items()
    )
    n    = len(day_list)
    best = 0.0

    # For each possible window start, scan ALL days to find which
    # ones fall in [window_start, window_start + 6].
    # O(D) outer * O(D) inner = O(D^2) total.
    for i in range(n):
        w_start  = day_list[i][0]
        w_end    = w_start + 6
        w_sum    = 0.0
        for j in range(n):                        # full scan, no early exit
            ord_j = day_list[j][0]
            if w_start <= ord_j <= w_end:
                w_sum += day_list[j][1]
        if w_sum > best:
            best = w_sum

    return best


def finalize(merged):
    """
    Compute final output from the fully merged aggregate.

    Returns dict mapping store_id -> {
        "total":        float  -- sum of all amounts
        "daily_peak":   float  -- highest single-day total
        "top_category": str    -- category with highest cumulative amount
                                  (ties broken alphabetically, ascending)
        "streak":       int    -- longest run of consecutive calendar days
        "peak_7day":    float  -- highest sum over any 7 consecutive calendar days
    }
    """
    result = {}

    for sid, data in merged.items():
        by_day = data["by_day"]
        by_cat = data["by_cat"]

        total      = sum(by_day.values())
        daily_peak = max(by_day.values())
        top_category = max(sorted(by_cat.keys()), key=lambda c: by_cat[c])

        sorted_days = sorted(by_day.keys())
        if not sorted_days:
            streak = 0
        else:
            longest = current = 1
            prev = sorted_days[0]
            for day in sorted_days[1:]:
                if day[:7] == prev[:7] and int(day[8:]) - int(prev[8:]) == 1:
                    current += 1
                else:
                    po = _to_ordinal(prev)
                    co = _to_ordinal(day)
                    current = current + 1 if co - po == 1 else 1
                if current > longest:
                    longest = current
                prev = day
            streak = longest

        peak_7day = _peak_7day(by_day)

        result[sid] = {
            "total":        total,
            "daily_peak":   daily_peak,
            "top_category": top_category,
            "streak":       streak,
            "peak_7day":    peak_7day,
        }

    return result


def run_pipeline(chunks):
    """
    Aggregate sales records from a list of chunks.

    chunks: list of lists of record dicts, each dict having keys:
        "store_id" : str
        "date"     : str  (YYYY-MM-DD)
        "amount"   : float
        "category" : str

    Returns the output of finalize() over all merged records.
    """
    accumulated = {}
    for chunk in chunks:
        partial     = aggregate_chunk(chunk)
        accumulated = merge_partials(accumulated, partial)
    return finalize(accumulated)
