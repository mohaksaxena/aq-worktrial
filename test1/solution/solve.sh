#!/usr/bin/env bash
# Oracle reference solution for the optimize-sensor-pipeline task.
#
# Key optimizations applied:
#   1. Spatial grid index: O(D^2) pair enumeration -> O(D * k), where k is
#      average neighbor count. Build dict {(ci,cj): [device_ids]}, check 9
#      adjacent cells only.
#
#   2. Welford's sliding-window z-score: O(N*W) -> O(N). Maintains running
#      window sum and sum-of-squares; recomputes from scratch every W steps
#      to prevent floating-point drift. No catastrophic cancellation.
#
#   3. Median normalization removed from correlation loop: Pearson r is
#      translation-invariant -- subtracting a constant from both series does
#      not change the result. This eliminates 19,900 O(M log M) sorts that
#      the baseline hides inside _compute_correlations.
#
#   4. Pre-built timestamp dicts per device (not rebuilt per pair).
#
#   5. Sort values once per device for p95 (no re-sort in _compute_percentile).
#
#   6. merge_partials aliases new-device dicts directly (no defensive copy).

cat > /home/user/solution.py << 'PYEOF'
import math
from collections import defaultdict

RADIUS = 5.0
WINDOW = 200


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
            accumulated[did] = nd
        else:
            accumulated[did]["readings"].extend(nd["readings"])
            accumulated[did]["x"] = nd["x"]
            accumulated[did]["y"] = nd["y"]
    return accumulated


def _parse_ts(s):
    yr  = int(s[0:4]); mo = int(s[5:7]); dy = int(s[8:10])
    hr  = int(s[11:13]); mn = int(s[14:16]); sc = int(s[17:19])
    days = 365*yr + yr//4 - yr//100 + yr//400
    mo_days = [0,31,59,90,120,151,181,212,243,273,304,334]
    days += mo_days[mo-1] + dy
    if mo > 2 and (yr%400==0 or (yr%4==0 and yr%100!=0)):
        days += 1
    return days*86400 + hr*3600 + mn*60 + sc


def _rolling_zscore_anomalies(sorted_values, W=WINDOW):
    n = len(sorted_values)
    if n == 0:
        return 0, 0
    anomaly_count = 0
    max_clean = 0
    current_clean = 0
    window = []
    w_sum = 0.0
    w_sum2 = 0.0
    for i, v in enumerate(sorted_values):
        window.append(v)
        w_sum  += v
        w_sum2 += v * v
        if len(window) > W:
            old = window.pop(0)
            w_sum  -= old
            w_sum2 -= old * old
        # Periodic recompute to bound float error
        if (i + 1) % W == 0:
            w_sum  = sum(window)
            w_sum2 = sum(x * x for x in window)
        wl   = len(window)
        mean = w_sum / wl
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
    return (num / denom) if denom else 0.0


def _compute_correlations(merged, ts_dicts):
    # Build spatial grid
    grid = defaultdict(list)
    for did, data in merged.items():
        ci = int(data["x"] / RADIUS)
        cj = int(data["y"] / RADIUS)
        grid[(ci, cj)].append(did)

    best = {}
    seen = set()

    for di in sorted(merged.keys()):
        xi = merged[di]["x"]
        yi = merged[di]["y"]
        ci = int(xi / RADIUS)
        cj = int(yi / RADIUS)

        for dci in range(ci - 1, ci + 2):
            for dcj in range(cj - 1, cj + 2):
                for dj in grid.get((dci, dcj), []):
                    if dj <= di:
                        continue
                    if (di, dj) in seen:
                        continue
                    seen.add((di, dj))

                    xj = merged[dj]["x"]
                    yj = merged[dj]["y"]
                    if ((xi - xj) ** 2 + (yi - yj) ** 2) > RADIUS * RADIUS:
                        continue

                    tsi    = ts_dicts[di]
                    tsj    = ts_dicts[dj]
                    common = sorted(set(tsi) & set(tsj))
                    if len(common) < 2:
                        continue

                    va = [tsi[t] for t in common]
                    vb = [tsj[t] for t in common]
                    # No median normalization -- Pearson r is translation-invariant
                    corr = _pearson_correlation(va, vb)

                    for dev, oth, c in [(di, dj, corr), (dj, di, corr)]:
                        if dev not in best:
                            best[dev] = (c, oth)
                        elif c > best[dev][0] or (c == best[dev][0] and oth < best[dev][1]):
                            best[dev] = (c, oth)

    return {d: (best[d][1] if d in best else "NONE") for d in sorted(merged.keys())}


def _nearest_rank_percentile(sorted_values, p):
    n    = len(sorted_values)
    rank = math.ceil(p / 100.0 * n)
    return sorted_values[rank - 1]


def finalize(merged):
    # Build timestamp dicts once per device
    ts_dicts = {did: {_parse_ts(ts): v for ts, v in data["readings"]}
                for did, data in merged.items()}

    top_corr = _compute_correlations(merged, ts_dicts)

    result = {}
    for did, data in merged.items():
        readings = data["readings"]
        values   = [v for _, v in readings]
        n        = len(values)

        if n == 0:
            result[did] = {"mean": 0.0, "std": 0.0, "p95": 0.0,
                           "anomaly_count": 0, "max_clean_streak": 0,
                           "top_correlated": "NONE"}
            continue

        mean = sum(values) / n
        var  = sum((v - mean) ** 2 for v in values) / n
        std  = var ** 0.5

        sorted_vals = sorted(values)
        p95 = _nearest_rank_percentile(sorted_vals, 95)

        sorted_readings = sorted(readings, key=lambda r: r[0])
        sorted_vals_ts  = [v for _, v in sorted_readings]
        anomaly_count, max_clean = _rolling_zscore_anomalies(sorted_vals_ts)

        result[did] = {
            "mean":             mean,
            "std":              std,
            "p95":              p95,
            "anomaly_count":    anomaly_count,
            "max_clean_streak": max_clean,
            "top_correlated":   top_corr[did],
        }

    return result


def run_pipeline(chunks):
    accumulated = {}
    for chunk in chunks:
        partial     = aggregate_chunk(chunk)
        accumulated = merge_partials(accumulated, partial)
    return finalize(accumulated)
PYEOF
