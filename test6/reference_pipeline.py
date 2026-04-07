"""
reference_pipeline.py -- optimized reference solution

Key optimizations:
  1. _peak_7day: O(D^2) double loop -> O(D log D) two-pointer sliding window
  2. merge_partials: remove unnecessary defaultdict copy for new stores
  3. _to_ordinal: called once per day during sort, not D times in inner loop
"""

from collections import defaultdict


def aggregate_chunk(records):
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
    for sid, nd in new_partial.items():
        if sid not in accumulated:
            # Alias directly -- no copy needed since merge_partials owns
            # accumulated and aggregate_chunk returns fresh dicts each call.
            accumulated[sid] = nd
        else:
            acc = accumulated[sid]
            for d, amt in nd["by_day"].items():
                acc["by_day"][d] += amt
            for cat, amt in nd["by_cat"].items():
                acc["by_cat"][cat] += amt
    return accumulated


def _to_ordinal(s):
    y, m, d = int(s[:4]), int(s[5:7]), int(s[8:])
    m = (m + 9) % 12
    y = y - m // 10
    return 365*y + y//4 - y//100 + y//400 + (m*306 + 5)//10 + d - 1


def _peak_7day(day_totals):
    """
    Two-pointer sliding window: O(D log D) for sorting, O(D) for the scan.

    Maintains a window [left, right] where all days span at most 6 ordinal
    days (7 inclusive calendar days). Advances right one step at a time,
    shrinks left as needed, tracks running sum and best seen.
    """
    if not day_totals:
        return 0.0

    # Convert and sort once -- _to_ordinal called exactly D times total.
    day_list = sorted((_to_ordinal(d), amt) for d, amt in day_totals.items())

    left       = 0
    window_sum = 0.0
    best       = 0.0

    for right in range(len(day_list)):
        window_sum += day_list[right][1]
        # Shrink left until window spans <= 6 ordinal days (7 calendar days)
        while day_list[right][0] - day_list[left][0] > 6:
            window_sum -= day_list[left][1]
            left += 1
        if window_sum > best:
            best = window_sum

    return best


def finalize(merged):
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
    accumulated = {}
    for chunk in chunks:
        partial     = aggregate_chunk(chunk)
        accumulated = merge_partials(accumulated, partial)
    return finalize(accumulated)
