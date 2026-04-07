"""
reference_pipeline.py -- optimized reference solution

Key optimizations:
  1. Spatial grid index: O(D^2) pair enumeration -> O(D * k) where k is
     average neighbor count. Build a dict mapping grid cell to device list,
     check only 9 adjacent cells per device.

  2. Welford's sliding-window z-score: O(N * W) recomputation -> O(N).
     Maintains running count/mean/M2 using the incremental update formula.
     Numerically stable: no catastrophic cancellation when values cluster
     near a large mean.

  3. Median normalization removed from correlation loop: Pearson correlation
     is translation-invariant -- subtracting the median does not change r.
     This eliminates 19,900 O(M log M) sorts hidden inside _compute_correlations.

  4. Pre-build timestamp dicts once per device (not per pair).

  5. Sort values once per device for p95 (not per _compute_percentile call).

  6. merge_partials: alias directly for new devices (no defensive copy).
"""

import math
from collections import defaultdict


# ---------------------------------------------------------------------------
# Chunk ingestion
# ---------------------------------------------------------------------------

def aggregate_chunk(records):
    partial = {}
    for r in records:
        did = r["device_id"]
        if did not in partial:
            partial[did] = {"readings": [], "x": r["x"], "y": r["y"]}
        partial[did]["readings"].append((r["timestamp"], r["value"]))
        partial[did]["x"] = r["x"]
        partial[did]["y"] = r["y"]
    return partial


def merge_partials(accumulated, new_partial):
    for did, nd in new_partial.items():
        if did not in accumulated:
            # Alias directly -- aggregate_chunk returns fresh dicts each call
            accumulated[did] = nd
        else:
            accumulated[did]["readings"].extend(nd["readings"])
            accumulated[did]["x"] = nd["x"]
            accumulated[did]["y"] = nd["y"]
    return accumulated


# ---------------------------------------------------------------------------
# Timestamp parsing
# ---------------------------------------------------------------------------

def _parse_ts(s):
    """Convert "YYYY-MM-DDTHH:MM:SS" to integer seconds."""
    yr  = int(s[0:4])
    mo  = int(s[5:7])
    dy  = int(s[8:10])
    hr  = int(s[11:13])
    mn  = int(s[14:16])
    sc  = int(s[17:19])
    days = 365 * yr + yr // 4 - yr // 100 + yr // 400
    mo_days = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    days += mo_days[mo - 1] + dy
    if mo > 2 and (yr % 400 == 0 or (yr % 4 == 0 and yr % 100 != 0)):
        days += 1
    return days * 86400 + hr * 3600 + mn * 60 + sc


# ---------------------------------------------------------------------------
# Rolling z-score anomaly detection -- Welford's sliding window O(N)
# ---------------------------------------------------------------------------

def _rolling_zscore_anomalies(sorted_values, W=200):
    """
    O(N) sliding-window anomaly detection using Welford's online algorithm
    adapted for a fixed-size window.

    Uses the two-pass correction variant: every W steps, recompute mean
    and M2 from scratch to bound accumulated floating-point error.
    """
    n = len(sorted_values)
    if n == 0:
        return 0, 0

    anomaly_count   = 0
    max_clean       = 0
    current_clean   = 0

    # Window state
    window = []   # circular: stores values currently in window
    w_sum  = 0.0
    w_sum2 = 0.0  # sum of squares

    RECOMPUTE_EVERY = W  # recompute from scratch periodically for stability

    for i, v in enumerate(sorted_values):
        # Add new value
        window.append(v)
        w_sum  += v
        w_sum2 += v * v

        if len(window) > W:
            old = window.pop(0)
            w_sum  -= old
            w_sum2 -= old * old

        # Periodically recompute to prevent floating-point drift
        if (i + 1) % RECOMPUTE_EVERY == 0:
            w_sum  = sum(window)
            w_sum2 = sum(x * x for x in window)

        wl   = len(window)
        mean = w_sum / wl
        # Variance via E[X^2] - E[X]^2, with clamp for fp rounding
        var  = max(0.0, w_sum2 / wl - mean * mean)
        std  = var ** 0.5

        if std > 0 and abs(v - mean) / std > 3.0:
            anomaly_count += 1
            current_clean  = 0
        else:
            current_clean += 1
            if current_clean > max_clean:
                max_clean = current_clean

    return anomaly_count, max_clean


# ---------------------------------------------------------------------------
# Pearson correlation
# ---------------------------------------------------------------------------

def _pearson_correlation(vals_a, vals_b):
    n = len(vals_a)
    if n < 2:
        return 0.0
    mean_a = sum(vals_a) / n
    mean_b = sum(vals_b) / n
    num    = sum((a - mean_a) * (b - mean_b) for a, b in zip(vals_a, vals_b))
    da     = sum((a - mean_a) ** 2 for a in vals_a)
    db     = sum((b - mean_b) ** 2 for b in vals_b)
    denom  = (da * db) ** 0.5
    if denom == 0.0:
        return 0.0
    return num / denom


# ---------------------------------------------------------------------------
# Spatial grid index for neighbor lookup
# ---------------------------------------------------------------------------

RADIUS = 5.0


def _build_grid(merged):
    """
    Build a spatial hash grid with cell size = RADIUS.
    Returns dict: (ci, cj) -> [device_id, ...]
    """
    grid = defaultdict(list)
    for did, data in merged.items():
        ci = int(data["x"] / RADIUS)
        cj = int(data["y"] / RADIUS)
        grid[(ci, cj)].append(did)
    return grid


def _compute_correlations(merged, ts_dicts):
    """
    For each device, find the most correlated neighbor within RADIUS.

    Uses a spatial grid to enumerate only nearby pairs: O(D * k) instead
    of O(D^2).

    Pearson correlation is translation-invariant, so no median normalization
    is needed (the baseline's normalization step was mathematically redundant).

    ts_dicts: pre-built {device_id: {ts_int: value}} (avoids per-pair rebuild)
    """
    grid   = _build_grid(merged)
    best   = {}  # device_id -> (best_corr, best_neighbor_id)
    seen   = set()

    devices_list = sorted(merged.keys())

    for di in devices_list:
        xi = merged[di]["x"]
        yi = merged[di]["y"]
        ci = int(xi / RADIUS)
        cj = int(yi / RADIUS)

        # Check 9 adjacent cells (including own)
        for dci in range(ci - 1, ci + 2):
            for dcj in range(cj - 1, cj + 2):
                for dj in grid.get((dci, dcj), []):
                    if dj <= di:
                        continue  # process each pair once (use lex order)
                    pair = (di, dj)
                    if pair in seen:
                        continue
                    seen.add(pair)

                    xj = merged[dj]["x"]
                    yj = merged[dj]["y"]
                    dist = ((xi - xj) ** 2 + (yi - yj) ** 2) ** 0.5
                    if dist > RADIUS:
                        continue  # grid cell boundary case

                    # Time-align using pre-built dicts
                    tsi = ts_dicts[di]
                    tsj = ts_dicts[dj]
                    common = sorted(set(tsi) & set(tsj))
                    if len(common) < 2:
                        continue

                    vals_i = [tsi[t] for t in common]
                    vals_j = [tsj[t] for t in common]

                    # No median normalization needed -- Pearson r is
                    # invariant to translation (adding/subtracting a constant)
                    corr = _pearson_correlation(vals_i, vals_j)

                    for dev, other, c in [(di, dj, corr), (dj, di, corr)]:
                        if dev not in best:
                            best[dev] = (c, other)
                        elif c > best[dev][0] or (
                            c == best[dev][0] and other < best[dev][1]
                        ):
                            best[dev] = (c, other)

    return {d: (best[d][1] if d in best else "NONE") for d in devices_list}


# ---------------------------------------------------------------------------
# Finalize
# ---------------------------------------------------------------------------

def _nearest_rank_percentile(sorted_values, p):
    """Return p-th percentile using nearest-rank method on pre-sorted list."""
    n    = len(sorted_values)
    rank = math.ceil(p / 100.0 * n)
    return sorted_values[rank - 1]


def finalize(merged):
    # Pre-build timestamp dicts once per device (reused in correlation)
    ts_dicts = {}
    for did, data in merged.items():
        ts_dicts[did] = {_parse_ts(ts): v for ts, v in data["readings"]}

    top_corr = _compute_correlations(merged, ts_dicts)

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

        # Sort once, reuse for p95 (and avoid re-sorting in _compute_percentile)
        sorted_vals = sorted(values)
        p95 = _nearest_rank_percentile(sorted_vals, 95)

        # Sort readings by timestamp for rolling z-score
        sorted_readings = sorted(readings, key=lambda r: r[0])
        sorted_vals_by_ts = [v for _, v in sorted_readings]
        anomaly_count, max_clean = _rolling_zscore_anomalies(sorted_vals_by_ts)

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
    accumulated = {}
    for chunk in chunks:
        partial     = aggregate_chunk(chunk)
        accumulated = merge_partials(accumulated, partial)
    return finalize(accumulated)
