"""
test_pipeline.py -- correctness tests and benchmark harness

Usage:
    python test_pipeline.py --target solution.py          # correctness only
    python test_pipeline.py --target solution.py --bench  # + benchmark
    python test_pipeline.py --baseline                    # check baseline (should FAIL bench)
    python test_pipeline.py --ref                         # check reference (should PASS bench)
"""

import sys
import time
import math
import random
import string
import argparse
import importlib.util
from collections import defaultdict

SPEED_THRESHOLD  = 4.0     # seconds -- baseline ~18s, reference ~1.2s
BENCH_N_RECORDS  = 800_000
BENCH_N_CHUNKS   = 50
BENCH_N_DEVICES  = 200
BENCH_N_MINUTES  = 43_200  # 30 days at minute resolution
BENCH_GRID_SIZE  = 50.0    # devices distributed in [0, GRID_SIZE)^2
BENCH_ROUNDS     = 3
RADIUS           = 5.0
WINDOW           = 200


def load_fn(path):
    spec = importlib.util.spec_from_file_location("mod", path)
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.run_pipeline


def _ts_from_epoch(epoch):
    """Convert epoch seconds back to YYYY-MM-DDTHH:MM:SS string (UTC)."""
    # Minimal inverse of _parse_ts for test generation
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def make_chunks(n_records, n_chunks, n_devices, n_minutes,
                grid_size=BENCH_GRID_SIZE, seed=42):
    rng = random.Random(seed)
    # Fixed device positions
    devices = [f"DEV_{i:03d}" for i in range(n_devices)]
    coords  = {d: (rng.uniform(0, grid_size), rng.uniform(0, grid_size))
               for d in devices}
    # Base timestamp: 2023-01-01T00:00:00
    base_epoch = 1672531200  # 2023-01-01 00:00:00 UTC
    per = n_records // n_chunks
    chunks = []
    for _ in range(n_chunks):
        chunk = []
        for _ in range(per):
            d    = rng.choice(devices)
            x, y = coords[d]
            ts_offset = rng.randint(0, n_minutes - 1) * 60
            ts   = _ts_from_epoch(base_epoch + ts_offset)
            val  = rng.gauss(100.0, 15.0)
            chunk.append({"device_id": d, "timestamp": ts,
                          "value": round(val, 4),
                          "x": x, "y": y})
        chunks.append(chunk)
    return chunks


# ---------------------------------------------------------------------------
# Independent naive verifier
# ---------------------------------------------------------------------------

def _parse_ts_naive(s):
    """Identical logic to pipeline._parse_ts."""
    yr  = int(s[0:4]); mo = int(s[5:7]); dy = int(s[8:10])
    hr  = int(s[11:13]); mn = int(s[14:16]); sc = int(s[17:19])
    days = 365*yr + yr//4 - yr//100 + yr//400
    mo_days = [0,31,59,90,120,151,181,212,243,273,304,334]
    days += mo_days[mo-1] + dy
    if mo > 2 and (yr%400==0 or (yr%4==0 and yr%100!=0)):
        days += 1
    return days*86400 + hr*3600 + mn*60 + sc


def _naive_percentile(values, p):
    sv = sorted(values)
    n  = len(sv)
    rank = math.ceil(p/100.0 * n)
    return sv[rank-1]


def _naive_rolling_zscore(readings, W=WINDOW):
    sorted_r = sorted(readings, key=lambda r: r[0])
    values   = [r[1] for r in sorted_r]
    n = len(values)
    anomaly_count = 0
    max_clean = 0
    current_clean = 0
    for i in range(n):
        start  = max(0, i - W + 1)
        window = values[start:i+1]
        wl     = len(window)
        mean   = sum(window) / wl
        var    = sum((x-mean)**2 for x in window) / wl
        std    = var**0.5
        if std > 0 and abs(values[i]-mean)/std > 3.0:
            anomaly_count += 1
            current_clean  = 0
        else:
            current_clean += 1
            if current_clean > max_clean:
                max_clean = current_clean
    return anomaly_count, max_clean


def _naive_pearson(va, vb):
    n = len(va)
    if n < 2:
        return 0.0
    ma = sum(va)/n; mb = sum(vb)/n
    num = sum((a-ma)*(b-mb) for a,b in zip(va,vb))
    da  = sum((a-ma)**2 for a in va)
    db  = sum((b-mb)**2 for b in vb)
    denom = (da*db)**0.5
    return (num/denom) if denom else 0.0


def naive_run(chunks):
    stores = defaultdict(lambda: {"readings": [], "x": 0.0, "y": 0.0})
    for chunk in chunks:
        for r in chunk:
            d = r["device_id"]
            stores[d]["readings"].append((r["timestamp"], r["value"]))
            stores[d]["x"] = r["x"]
            stores[d]["y"] = r["y"]

    # Build top_correlated for each device
    devices = sorted(stores.keys())
    ts_dicts = {}
    for d in devices:
        ts_dicts[d] = {_parse_ts_naive(ts): v for ts, v in stores[d]["readings"]}

    best_corr = {}
    for i, di in enumerate(devices):
        xi, yi = stores[di]["x"], stores[di]["y"]
        for j in range(i+1, len(devices)):
            dj = devices[j]
            xj, yj = stores[dj]["x"], stores[dj]["y"]
            dist = ((xi-xj)**2 + (yi-yj)**2)**0.5
            if dist > RADIUS:
                continue
            common = sorted(set(ts_dicts[di]) & set(ts_dicts[dj]))
            if len(common) < 2:
                continue
            va = [ts_dicts[di][t] for t in common]
            vb = [ts_dicts[dj][t] for t in common]
            c  = _naive_pearson(va, vb)
            for dev, oth in [(di, dj), (dj, di)]:
                if dev not in best_corr:
                    best_corr[dev] = (c, oth)
                elif c > best_corr[dev][0] or (c == best_corr[dev][0] and oth < best_corr[dev][1]):
                    best_corr[dev] = (c, oth)

    result = {}
    for d in devices:
        readings = stores[d]["readings"]
        values   = [v for _, v in readings]
        n        = len(values)
        mean = sum(values)/n
        var  = sum((v-mean)**2 for v in values)/n
        std  = var**0.5
        p95  = _naive_percentile(values, 95)
        ac, mc = _naive_rolling_zscore(readings)
        result[d] = {
            "mean":             mean,
            "std":              std,
            "p95":              p95,
            "anomaly_count":    ac,
            "max_clean_streak": mc,
            "top_correlated":   best_corr[d][1] if d in best_corr else "NONE",
        }
    return result


def norm(r, tol=4):
    return {d: {
        "mean":             round(v["mean"],  tol),
        "std":              round(v["std"],   tol),
        "p95":              round(v["p95"],   tol),
        "anomaly_count":    v["anomaly_count"],
        "max_clean_streak": v["max_clean_streak"],
        "top_correlated":   v["top_correlated"],
    } for d, v in r.items()}


# ---------------------------------------------------------------------------
# Fixed test cases
# ---------------------------------------------------------------------------

# Helper to build a minimal chunk
def _rec(did, ts, val, x, y, cat=None):
    return {"device_id": did, "timestamp": ts, "value": val, "x": x, "y": y}


FIXED = [

    # 1. Empty input
    ("empty input", [], {}),

    # 2. Single device, single reading
    ("single device single reading", [[
        _rec("A", "2023-01-01T00:00:00", 42.0, 1.0, 1.0),
    ]], {"A": {
        "mean": 42.0, "std": 0.0, "p95": 42.0,
        "anomaly_count": 0, "max_clean_streak": 1,
        "top_correlated": "NONE",
    }}),

    # 3. Population vs sample std -- 2 readings, verify population formula
    # mean = 5, var_population = ((4-5)^2 + (6-5)^2)/2 = 1.0, std = 1.0
    # sample std = sqrt(2) ≈ 1.4142 -- test distinguishes them
    ("population std not sample", [[
        _rec("S", "2023-01-01T00:00:00", 4.0, 0.0, 0.0),
        _rec("S", "2023-01-01T00:01:00", 6.0, 0.0, 0.0),
    ]], {"S": {
        "mean": 5.0, "std": 1.0, "p95": 6.0,
        "anomaly_count": 0, "max_clean_streak": 2,
        "top_correlated": "NONE",
    }}),

    # 4. Nearest-rank percentile (not linear interpolation)
    # 10 values [1..10], p95: rank=ceil(0.95*10)=10, sv[9]=10
    # linear interpolation would give 9.55 -- nearest-rank gives 10
    ("nearest-rank p95 vs interpolation", [[
        _rec("P", f"2023-01-01T00:{i:02d}:00", float(i+1), 0.0, 0.0)
        for i in range(10)
    ]], {"P": {
        "mean": 5.5, "std": round(math.sqrt(8.25), 4), "p95": 10.0,
        "anomaly_count": 0, "max_clean_streak": 10,
        "top_correlated": "NONE",
    }}),

    # 5. Two devices within radius -- perfectly correlated
    # DEV_X at (0,0), DEV_Y at (3,0) -- dist=3 < 5 -> neighbors
    # Both have identical readings -> Pearson r=1.0 -> each other is top_correlated
    # mean=15, var=((10-15)^2+(20-15)^2+(15-15)^2)/3 = 50/3, std=sqrt(50/3)
    ("two devices within radius perfectly correlated", [[
        _rec("DEV_X", "2023-01-01T00:00:00", 10.0, 0.0, 0.0),
        _rec("DEV_X", "2023-01-01T00:01:00", 20.0, 0.0, 0.0),
        _rec("DEV_X", "2023-01-01T00:02:00", 15.0, 0.0, 0.0),
        _rec("DEV_Y", "2023-01-01T00:00:00", 10.0, 3.0, 0.0),
        _rec("DEV_Y", "2023-01-01T00:01:00", 20.0, 3.0, 0.0),
        _rec("DEV_Y", "2023-01-01T00:02:00", 15.0, 3.0, 0.0),
    ]], {
        "DEV_X": {"mean": 15.0, "std": round(math.sqrt(50/3), 4),
                  "p95": 20.0, "anomaly_count": 0, "max_clean_streak": 3,
                  "top_correlated": "DEV_Y"},
        "DEV_Y": {"mean": 15.0, "std": round(math.sqrt(50/3), 4),
                  "p95": 20.0, "anomaly_count": 0, "max_clean_streak": 3,
                  "top_correlated": "DEV_X"},
    }),

    # 6. Two devices outside radius -- no neighbor
    # DEV_A at (0,0), DEV_B at (6,0) -- dist=6 > 5 -> "NONE"
    ("two devices outside radius", [[
        _rec("DEV_A", "2023-01-01T00:00:00", 10.0, 0.0, 0.0),
        _rec("DEV_A", "2023-01-01T00:01:00", 20.0, 0.0, 0.0),
        _rec("DEV_B", "2023-01-01T00:00:00", 10.0, 6.0, 0.0),
        _rec("DEV_B", "2023-01-01T00:01:00", 20.0, 6.0, 0.0),
    ]], {
        "DEV_A": {"mean": 15.0, "std": 5.0, "p95": 20.0,
                  "anomaly_count": 0, "max_clean_streak": 2,
                  "top_correlated": "NONE"},
        "DEV_B": {"mean": 15.0, "std": 5.0, "p95": 20.0,
                  "anomaly_count": 0, "max_clean_streak": 2,
                  "top_correlated": "NONE"},
    }),

    # 7. Fewer than 2 common timestamps -- not a valid neighbor
    # DEV_M and DEV_N share only 1 timestamp -> correlation undefined -> "NONE"
    ("fewer than 2 common timestamps not a neighbor", [[
        _rec("DEV_M", "2023-01-01T00:00:00", 10.0, 0.0, 0.0),
        _rec("DEV_M", "2023-01-01T00:01:00", 20.0, 0.0, 0.0),
        _rec("DEV_N", "2023-01-01T00:00:00", 10.0, 1.0, 0.0),  # only this ts shared
        _rec("DEV_N", "2023-01-01T00:02:00", 30.0, 1.0, 0.0),
    ]], {
        "DEV_M": {"mean": 15.0, "std": 5.0, "p95": 20.0,
                  "anomaly_count": 0, "max_clean_streak": 2,
                  "top_correlated": "NONE"},
        "DEV_N": {"mean": 20.0, "std": 10.0, "p95": 30.0,
                  "anomaly_count": 0, "max_clean_streak": 2,
                  "top_correlated": "NONE"},
    }),

    # 8. top_correlated tie-breaking by device_id ascending
    # DEV_C at center (0,0), DEV_A at (-3,0) dist=3, DEV_B at (3,0) dist=3
    # dist(DEV_A, DEV_B) = 6 > 5 -> A and B are NOT mutual neighbors
    # All three have identical readings [1,2,3] -> r=1.0 for both pairs (A,C) and (B,C)
    # DEV_C sees both DEV_A and DEV_B with r=1.0; tie -> DEV_A (lex first)
    # DEV_A sees only DEV_C -> top_correlated = DEV_C
    # DEV_B sees only DEV_C -> top_correlated = DEV_C
    ("tie-breaking by device_id ascending", [[
        _rec("DEV_A", "2023-01-01T00:00:00", 1.0, -3.0, 0.0),
        _rec("DEV_A", "2023-01-01T00:01:00", 2.0, -3.0, 0.0),
        _rec("DEV_A", "2023-01-01T00:02:00", 3.0, -3.0, 0.0),
        _rec("DEV_B", "2023-01-01T00:00:00", 1.0, 3.0, 0.0),
        _rec("DEV_B", "2023-01-01T00:01:00", 2.0, 3.0, 0.0),
        _rec("DEV_B", "2023-01-01T00:02:00", 3.0, 3.0, 0.0),
        _rec("DEV_C", "2023-01-01T00:00:00", 1.0, 0.0, 0.0),
        _rec("DEV_C", "2023-01-01T00:01:00", 2.0, 0.0, 0.0),
        _rec("DEV_C", "2023-01-01T00:02:00", 3.0, 0.0, 0.0),
    ]], {
        "DEV_A": {"mean": 2.0, "std": round(math.sqrt(2/3), 4), "p95": 3.0,
                  "anomaly_count": 0, "max_clean_streak": 3,
                  "top_correlated": "DEV_C"},
        "DEV_B": {"mean": 2.0, "std": round(math.sqrt(2/3), 4), "p95": 3.0,
                  "anomaly_count": 0, "max_clean_streak": 3,
                  "top_correlated": "DEV_C"},
        "DEV_C": {"mean": 2.0, "std": round(math.sqrt(2/3), 4), "p95": 3.0,
                  "anomaly_count": 0, "max_clean_streak": 3,
                  "top_correlated": "DEV_A"},
    }),

    # 9. Anomaly detection -- clear outlier
    # 100 readings near 100.0 (std~1), then one at 200 -> z > 3 -> anomaly
    ("clear anomaly detected", [[
        _rec("Q", f"2023-01-01T{h:02d}:{m:02d}:00", 100.0 + (i % 3) - 1.0,
             0.0, 0.0)
        for i, (h, m) in enumerate(
            [(h, m) for h in range(2) for m in range(50)]
        )
    ] + [
        _rec("Q", "2023-01-01T02:00:00", 200.0, 0.0, 0.0),
    ]], None),  # None = just check anomaly_count >= 1 (checked in test runner)

    # 10. Multi-chunk: same device split across chunks
    ("multi-chunk same device", [
        [_rec("Z", "2023-01-01T00:00:00", 10.0, 0.0, 0.0),
         _rec("Z", "2023-01-01T00:01:00", 20.0, 0.0, 0.0)],
        [_rec("Z", "2023-01-01T00:02:00", 30.0, 0.0, 0.0),
         _rec("Z", "2023-01-01T00:03:00", 40.0, 0.0, 0.0)],
    ], {"Z": {
        "mean": 25.0,
        "std":  round(math.sqrt(125.0), 4),
        "p95":  40.0,
        "anomaly_count": 0,
        "max_clean_streak": 4,
        "top_correlated": "NONE",
    }}),
]


# ---------------------------------------------------------------------------
# Test runner
# ---------------------------------------------------------------------------

def run_tests(fn, label):
    print(f"\n{'='*60}\nCorrectness: {label}\n{'='*60}")
    passed = failed = 0

    for desc, chunks, expected in FIXED:
        try:
            got = fn(chunks)
        except Exception as e:
            print(f"  FAIL  {desc}  (exception: {e})")
            failed += 1
            continue

        if expected is None:
            # Special case: just check anomaly_count >= 1
            ac = got.get("Q", {}).get("anomaly_count", 0)
            if ac >= 1:
                print(f"  PASS  {desc}")
                passed += 1
            else:
                print(f"  FAIL  {desc}  (anomaly_count={ac}, expected >= 1)")
                failed += 1
            continue

        ng = norm(got)
        ne = norm(expected) if expected else {}
        if ng == ne:
            print(f"  PASS  {desc}")
            passed += 1
        else:
            print(f"  FAIL  {desc}")
            for d in ne:
                if ng.get(d) != ne[d]:
                    print(f"    {d}: expected {ne[d]}")
                    print(f"           got      {ng.get(d)}")
            for d in ng:
                if d not in ne:
                    print(f"    unexpected device {d}: {ng[d]}")
            failed += 1

    # Randomized tests vs naive verifier (small sizes for correctness only)
    for n_rec, n_dev, seed in [(2_000, 10, 1), (10_000, 20, 2), (50_000, 30, 3)]:
        chunks   = make_chunks(n_rec, 5, n_dev, 1440, seed=seed)
        expected = naive_run(chunks)
        try:
            got = fn(chunks)
        except Exception as e:
            print(f"  FAIL  randomized n={n_rec} devices={n_dev} seed={seed} (exception: {e})")
            failed += 1
            continue
        ng, ne = norm(got), norm(expected)
        desc = f"randomized n={n_rec:,} devices={n_dev} seed={seed}"
        if ng == ne:
            print(f"  PASS  {desc}")
            passed += 1
        else:
            bad = [(d, ne[d], ng.get(d)) for d in ne if ng.get(d) != ne[d]]
            print(f"  FAIL  {desc}  ({len(bad)} device(s) wrong)")
            for d, ex, got_d in bad[:2]:
                print(f"    {d}: expected {ex}")
                print(f"         got      {got_d}")
            failed += 1

    print(f"\n  {passed} passed, {failed} failed")
    return failed == 0


def run_bench(fn, label):
    print(f"\n{'='*60}\nBenchmark: {label}")
    print(f"  {BENCH_N_RECORDS:,} records | {BENCH_N_CHUNKS} chunks | "
          f"{BENCH_N_DEVICES} devices | threshold {SPEED_THRESHOLD}s\n{'='*60}")
    chunks = make_chunks(BENCH_N_RECORDS, BENCH_N_CHUNKS,
                         BENCH_N_DEVICES, BENCH_N_MINUTES, seed=99)
    times = []
    for i in range(BENCH_ROUNDS):
        t0 = time.perf_counter()
        fn(chunks)
        t1 = time.perf_counter()
        times.append(t1 - t0)
        print(f"  round {i+1}: {times[-1]:.3f}s")
    best = min(times)
    ok   = best <= SPEED_THRESHOLD
    print(f"\n  best={best:.3f}s  {'PASS' if ok else 'FAIL'}")
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench",    action="store_true")
    parser.add_argument("--target",   default=None,       help="path to solution")
    parser.add_argument("--baseline", action="store_true", help="test pipeline.py")
    parser.add_argument("--ref",      action="store_true", help="test reference_pipeline.py")
    args = parser.parse_args()

    targets = []
    if args.target:   targets.append(args.target)
    if args.baseline: targets.append("pipeline.py")
    if args.ref:      targets.append("reference_pipeline.py")
    if not targets:
        print("Specify --target path, --baseline, or --ref")
        sys.exit(1)

    all_ok = True
    for path in targets:
        fn     = load_fn(path)
        all_ok &= run_tests(fn, path)
        if args.bench:
            all_ok &= run_bench(fn, path)

    sys.exit(0 if all_ok else 1)
