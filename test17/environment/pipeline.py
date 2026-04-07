"""
pipeline.py -- sensor anomaly-detection pipeline

Processes sensor readings from multiple devices pre-split into chunks.

Public API: run_pipeline(chunks) -> dict

Constraints for your solution (solution.py):
  - stdlib only
  - run_pipeline(chunks) signature must not change
  - Output dict structure must be identical
  - Must pass all tests in test_pipeline.py
"""

import math
from collections import defaultdict


# ---------------------------------------------------------------------------
# Chunk ingestion
# ---------------------------------------------------------------------------

def aggregate_chunk(records):
    """
    Accumulate per-device readings and coordinates from one chunk.

    Returns:
        {device_id: {"readings": [(ts_str, value), ...], "x": float, "y": float}}

    Note: x and y are fixed per device; the last-seen values are used.
    """
    partial = {}
    for r in records:
        did = r["device_id"]
        if did not in partial:
            partial[did] = {"readings": [], "x": r["x"], "y": r["y"]}
        partial[did]["readings"].append((r["timestamp"], r["value"]))
        # Keep coordinates updated (they are fixed per device, so any update is fine)
        partial[did]["x"] = r["x"]
        partial[did]["y"] = r["y"]
    return partial


def merge_partials(accumulated, new_partial):
    """
    Merge new_partial into accumulated.

    Note: creates new dicts for new devices rather than aliasing,
    to avoid mutation bugs across chunks.
    """
    for did, nd in new_partial.items():
        if did not in accumulated:
            # RED HERRING: copies the readings list unnecessarily
            accumulated[did] = {
                "readings": list(nd["readings"]),
                "x": nd["x"],
                "y": nd["y"],
            }
        else:
            accumulated[did]["readings"].extend(nd["readings"])
            accumulated[did]["x"] = nd["x"]
            accumulated[did]["y"] = nd["y"]
    return accumulated


# ---------------------------------------------------------------------------
# Timestamp parsing
# ---------------------------------------------------------------------------

def _parse_ts(s):
    """
    Convert "YYYY-MM-DDTHH:MM:SS" to a Unix-like integer (seconds since
    a fixed epoch). Called once per record -- O(N) total.
    """
    # Manual parse: no datetime import needed
    yr  = int(s[0:4])
    mo  = int(s[5:7])
    dy  = int(s[8:10])
    hr  = int(s[11:13])
    mn  = int(s[14:16])
    sc  = int(s[17:19])
    # Days from year 1 (rough but consistent -- we only need ordering/equality)
    days = 365 * yr + yr // 4 - yr // 100 + yr // 400
    mo_days = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    days += mo_days[mo - 1] + dy
    # Leap-day correction
    if mo > 2 and (yr % 400 == 0 or (yr % 4 == 0 and yr % 100 != 0)):
        days += 1
    return days * 86400 + hr * 3600 + mn * 60 + sc


# ---------------------------------------------------------------------------
# Percentile (nearest-rank method)
# ---------------------------------------------------------------------------

def _compute_percentile(values, p):
    """
    Return the p-th percentile of values using the nearest-rank method.

    rank = ceil(p / 100 * n), return sorted_values[rank - 1].

    WARNING: sorts the input on every call -- O(N log N) per call.
    """
    if not values:
        return 0.0
    sv = sorted(values)
    n  = len(sv)
    rank = math.ceil(p / 100.0 * n)
    return sv[rank - 1]


# ---------------------------------------------------------------------------
# Rolling z-score anomaly detection
# ---------------------------------------------------------------------------

def _rolling_zscore_anomalies(readings, W=200):
    """
    Compute anomaly count and longest clean streak using a rolling
    z-score with window size W.

    A reading is anomalous if |z| > 3.0, where z = (value - mean) / std
    computed over the last W readings (inclusive).

    If std == 0 in a window, the reading is NOT anomalous.

    Returns: (anomaly_count, max_clean_streak)

    This implementation is O(N * W) -- recomputes mean and std from
    scratch for every reading.
    """
    # Sort by timestamp
    sorted_readings = sorted(readings, key=lambda r: r[0])
    values = [r[1] for r in sorted_readings]
    n = len(values)
    if n == 0:
        return 0, 0

    anomaly_count = 0
    max_clean = 0
    current_clean = 0

    for i in range(n):
        start = max(0, i - W + 1)
        window = values[start:i + 1]
        w_len = len(window)
        mean = sum(window) / w_len
        # Population variance
        var = sum((x - mean) ** 2 for x in window) / w_len
        std = var ** 0.5

        if std > 0 and abs(values[i] - mean) / std > 3.0:
            anomaly_count += 1
            current_clean = 0
        else:
            current_clean += 1
            if current_clean > max_clean:
                max_clean = current_clean

    return anomaly_count, max_clean


# ---------------------------------------------------------------------------
# Pearson correlation
# ---------------------------------------------------------------------------

def _pearson_correlation(vals_a, vals_b):
    """
    Compute Pearson correlation coefficient for two aligned lists.
    Returns 0.0 if either list has zero variance.
    """
    n = len(vals_a)
    if n < 2:
        return 0.0
    mean_a = sum(vals_a) / n
    mean_b = sum(vals_b) / n
    num = sum((a - mean_a) * (b - mean_b) for a, b in zip(vals_a, vals_b))
    denom_a = sum((a - mean_a) ** 2 for a in vals_a)
    denom_b = sum((b - mean_b) ** 2 for b in vals_b)
    denom = (denom_a * denom_b) ** 0.5
    if denom == 0.0:
        return 0.0
    return num / denom


# ---------------------------------------------------------------------------
# Pairwise correlation with spatial filtering
# ---------------------------------------------------------------------------

RADIUS = 5.0


def _compute_correlations(merged):
    """
    For each device, find the most correlated neighbor within radius R=5.0.

    Uses Pearson correlation on time-aligned readings (only timestamps
    present in BOTH devices). Requires at least 2 common timestamps.

    Ties broken by device_id ascending. Returns "NONE" if no valid neighbor.

    This implementation iterates ALL pairs O(D^2) and uses set intersection
    for time alignment. It also calls _compute_percentile inside the loop
    to median-normalize values before computing Pearson correlation.
    """
    devices = sorted(merged.keys())
    D = len(devices)

    # best[device] = (best_corr, best_neighbor_id)
    best = {}

    for i in range(D):
        for j in range(i + 1, D):
            di = devices[i]
            dj = devices[j]

            xi, yi = merged[di]["x"], merged[di]["y"]
            xj, yj = merged[dj]["x"], merged[dj]["y"]

            # Distance check -- correct, but pair enumeration is still O(D^2)
            dist = ((xi - xj) ** 2 + (yi - yj) ** 2) ** 0.5
            if dist > RADIUS:
                continue

            # Time-align via set intersection (rebuilt every pair)
            ts_i = {_parse_ts(ts): v for ts, v in merged[di]["readings"]}
            ts_j = {_parse_ts(ts): v for ts, v in merged[dj]["readings"]}
            common = sorted(set(ts_i) & set(ts_j))
            if len(common) < 2:
                continue

            vals_i = [ts_i[t] for t in common]
            vals_j = [ts_j[t] for t in common]

            # HIDDEN BOTTLENECK: median normalization via _compute_percentile.
            # Pearson correlation is translation-invariant, so subtracting
            # the median has no effect on the result -- but this costs
            # O(M log M) per pair for each of the two devices.
            med_i = _compute_percentile(vals_i, 50)
            med_j = _compute_percentile(vals_j, 50)
            norm_i = [v - med_i for v in vals_i]
            norm_j = [v - med_j for v in vals_j]

            corr = _pearson_correlation(norm_i, norm_j)

            # Update best for both directions
            for dev, other, c in [(di, dj, corr), (dj, di, corr)]:
                if dev not in best:
                    best[dev] = (c, other)
                elif c > best[dev][0] or (c == best[dev][0] and other < best[dev][1]):
                    best[dev] = (c, other)

    return {d: (best[d][1] if d in best else "NONE") for d in devices}


# ---------------------------------------------------------------------------
# Finalize
# ---------------------------------------------------------------------------

def finalize(merged):
    """
    Compute final output from the fully merged per-device data.

    Returns dict mapping device_id -> {
        "mean":             float  -- arithmetic mean of all readings
        "std":              float  -- population standard deviation
        "p95":              float  -- 95th percentile (nearest-rank)
        "anomaly_count":    int    -- readings with |z-score| > 3.0
                                      (rolling window W=200)
        "max_clean_streak": int    -- longest run of consecutive
                                      non-anomalous readings
        "top_correlated":   str    -- device_id of most correlated
                                      neighbor within R=5.0 (or "NONE")
    }
    """
    # Compute correlations across all devices (expensive)
    top_corr = _compute_correlations(merged)

    result = {}
    for did, data in merged.items():
        readings = data["readings"]
        values   = [v for _, v in readings]
        n        = len(values)

        if n == 0:
            result[did] = {
                "mean": 0.0, "std": 0.0, "p95": 0.0,
                "anomaly_count": 0, "max_clean_streak": 0,
                "top_correlated": "NONE",
            }
            continue

        mean = sum(values) / n
        var  = sum((v - mean) ** 2 for v in values) / n
        std  = var ** 0.5
        p95  = _compute_percentile(values, 95)

        anomaly_count, max_clean = _rolling_zscore_anomalies(readings)

        result[did] = {
            "mean":             mean,
            "std":              std,
            "p95":              p95,
            "anomaly_count":    anomaly_count,
            "max_clean_streak": max_clean,
            "top_correlated":   top_corr[did],
        }

    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_pipeline(chunks):
    """
    Aggregate sensor readings from a list of chunks.

    chunks: list of lists of record dicts, each dict having keys:
        "device_id" : str
        "timestamp" : str  (YYYY-MM-DDTHH:MM:SS)
        "value"     : float
        "x"         : float  (device x-coordinate, fixed per device)
        "y"         : float  (device y-coordinate, fixed per device)

    Returns the output of finalize() over all merged records.
    """
    accumulated = {}
    for chunk in chunks:
        partial     = aggregate_chunk(chunk)
        accumulated = merge_partials(accumulated, partial)
    return finalize(accumulated)


if __name__ == "__main__":
    import cProfile
    import pstats
    import io
    import sys
    sys.path.insert(0, ".")
    from test_pipeline import make_chunks

    print("Generating benchmark input...", flush=True)
    chunks = make_chunks(800_000, 50, 200, 43_200, seed=99)

    print("Profiling run_pipeline()...", flush=True)
    pr = cProfile.Profile()
    pr.enable()
    run_pipeline(chunks)
    pr.disable()

    s = io.StringIO()
    ps = pstats.Stats(pr, stream=s).sort_stats("tottime")
    ps.print_stats()
    print(s.getvalue())
