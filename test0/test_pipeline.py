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
import random
import string
import argparse
import importlib.util
from datetime import date, timedelta
from collections import defaultdict

SPEED_THRESHOLD   = 2.0    # seconds -- baseline ~5.5s, reference ~0.6s
BENCH_N_RECORDS   = 500_000
BENCH_N_CHUNKS    = 50
BENCH_DATE_RANGE  = 1095   # 3 years -> D~1080 -> O(D^2) is painful
BENCH_ROUNDS      = 3


def load_fn(path):
    spec = importlib.util.spec_from_file_location("mod", path)
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.run_pipeline


def make_chunks(n_records, n_chunks, n_stores=100, n_cats=10,
                date_range_days=BENCH_DATE_RANGE, seed=42):
    rng    = random.Random(seed)
    stores = [f"STORE_{i:03d}" for i in range(n_stores)]
    cats   = [f"CAT_{c}"       for c in string.ascii_uppercase[:n_cats]]
    start  = date(2022, 1, 1)
    per    = n_records // n_chunks
    return [
        [{"store_id": rng.choice(stores),
          "date":     (start + timedelta(days=rng.randint(0, date_range_days-1))).strftime("%Y-%m-%d"),
          "amount":   round(rng.uniform(1.0, 500.0), 2),
          "category": rng.choice(cats)}
         for _ in range(per)]
        for _ in range(n_chunks)
    ]


# ---- independent naive verifier ----

def _to_ord(s):
    y, m, d = int(s[:4]), int(s[5:7]), int(s[8:])
    m = (m+9)%12; y = y - m//10
    return 365*y + y//4 - y//100 + y//400 + (m*306+5)//10 + d - 1

def _naive_peak7(by_day):
    if not by_day:
        return 0.0
    dl   = sorted((_to_ord(d), a) for d, a in by_day.items())
    best = 0.0
    for i in range(len(dl)):
        ws = dl[i][0]; we = ws + 6
        s  = sum(a for o, a in dl if ws <= o <= we)
        best = max(best, s)
    return best

def naive_run(chunks):
    stores = defaultdict(lambda: {"by_day": defaultdict(float),
                                   "by_cat": defaultdict(float)})
    for chunk in chunks:
        for r in chunk:
            stores[r["store_id"]]["by_day"][r["date"]]     += r["amount"]
            stores[r["store_id"]]["by_cat"][r["category"]] += r["amount"]

    result = {}
    for sid, data in stores.items():
        by_day = data["by_day"]; by_cat = data["by_cat"]
        total  = sum(by_day.values())
        dp     = max(by_day.values())
        top    = max(sorted(by_cat), key=lambda c: by_cat[c])
        sdays  = sorted(by_day)
        streak = longest = current = (1 if sdays else 0)
        prev   = sdays[0] if sdays else None
        for day in sdays[1:]:
            current = current+1 if _to_ord(day)-_to_ord(prev)==1 else 1
            longest = max(longest, current)
            prev    = day
        result[sid] = {
            "total":        round(total, 8),
            "daily_peak":   round(dp,    8),
            "top_category": top,
            "streak":       longest,
            "peak_7day":    round(_naive_peak7(by_day), 8),
        }
    return result


def norm(r):
    return {sid: {
        "total":        round(v["total"],      4),
        "daily_peak":   round(v["daily_peak"], 4),
        "top_category": v["top_category"],
        "streak":       v["streak"],
        "peak_7day":    round(v["peak_7day"],  4),
    } for sid, v in r.items()}


# ---- fixed test cases (all expected values verified against both implementations) ----

FIXED = [

    ("empty input", [], {}),

    ("single record", [[
        {"store_id":"A","date":"2023-06-15","amount":100.0,"category":"X"}
    ]], {"A":{"total":100.0,"daily_peak":100.0,"top_category":"X",
              "streak":1,"peak_7day":100.0}}),

    ("streak across month boundary", [[
        {"store_id":"M","date":"2023-01-30","amount":10.0,"category":"Z"},
        {"store_id":"M","date":"2023-01-31","amount":20.0,"category":"Z"},
        {"store_id":"M","date":"2023-02-01","amount":30.0,"category":"Z"},
        {"store_id":"M","date":"2023-02-03","amount":5.0, "category":"Z"},
    ]], {"M":{"total":65.0,"daily_peak":30.0,"top_category":"Z",
              "streak":3,"peak_7day":65.0}}),
    # window [Jan30, Feb5] = 10+20+30+5 = 65

    ("peak_7day: sparse dates, best window not at start", [[
        {"store_id":"P","date":"2023-01-01","amount":10.0,"category":"A"},
        {"store_id":"P","date":"2023-01-05","amount":50.0,"category":"A"},
        {"store_id":"P","date":"2023-01-06","amount":50.0,"category":"A"},
        {"store_id":"P","date":"2023-01-10","amount":10.0,"category":"A"},
    ]], {"P":{"total":120.0,"daily_peak":50.0,"top_category":"A",
              "streak":2,"peak_7day":110.0}}),
    # [Jan5,Jan11] = 50+50+10 = 110

    ("peak_7day: gap in middle, window should not cross far gap", [[
        {"store_id":"G","date":"2023-03-01","amount":50.0,"category":"A"},
        {"store_id":"G","date":"2023-03-05","amount":40.0,"category":"A"},
        {"store_id":"G","date":"2023-03-20","amount":99.0,"category":"A"},
    ]], {"G":{"total":189.0,"daily_peak":99.0,"top_category":"A",
              "streak":1,"peak_7day":99.0}}),
    # [Mar1,Mar7]=90, [Mar5,Mar11]=40, [Mar20,Mar26]=99

    ("top_category tie broken alphabetically", [[
        {"store_id":"T","date":"2023-05-01","amount":30.0,"category":"Beta"},
        {"store_id":"T","date":"2023-05-01","amount":30.0,"category":"Alpha"},
    ]], {"T":{"total":60.0,"daily_peak":60.0,"top_category":"Alpha",
              "streak":1,"peak_7day":60.0}}),

    ("multi-chunk: dates split across chunks", [
        [{"store_id":"S","date":"2023-06-01","amount":10.0,"category":"X"},
         {"store_id":"S","date":"2023-06-02","amount":20.0,"category":"X"}],
        [{"store_id":"S","date":"2023-06-02","amount":5.0, "category":"Y"},
         {"store_id":"S","date":"2023-06-08","amount":40.0,"category":"X"}],
    ], {"S":{"total":75.0,"daily_peak":40.0,"top_category":"X",
             "streak":2,"peak_7day":65.0}}),
    # Jun02 total=25, [Jun2,Jun8]=25+40=65

    ("peak_7day: exactly 7-day inclusive window boundary", [[
        {"store_id":"B","date":"2023-01-01","amount":5.0,"category":"A"},
        {"store_id":"B","date":"2023-01-07","amount":5.0,"category":"A"},  # ordinal diff=6 -- IN [Jan1,Jan7]
        {"store_id":"B","date":"2023-01-08","amount":99.0,"category":"A"}, # ordinal diff=7 -- OUT of [Jan1,Jan7]
    ]], {"B":{"total":109.0,"daily_peak":99.0,"top_category":"A",
              "streak":2,"peak_7day":104.0}}),
    # [Jan1,Jan7]=5+5=10, [Jan7,Jan13]=5+99=104 -> peak=104. Jan07+Jan08 consecutive -> streak=2

]


def run_tests(fn, label):
    print(f"\n{'='*60}\nCorrectness: {label}\n{'='*60}")
    passed = failed = 0

    for desc, chunks, expected in FIXED:
        got = fn(chunks)
        ng  = norm(got)
        ne  = norm(expected) if expected else {}
        if ng == ne:
            print(f"  PASS  {desc}")
            passed += 1
        else:
            print(f"  FAIL  {desc}")
            for sid in ne:
                if ng.get(sid) != ne[sid]:
                    print(f"    {sid}: expected {ne[sid]}")
                    print(f"           got      {ng.get(sid)}")
            failed += 1

    for n, nc, seed in [(5_000,5,1), (50_000,10,2), (200_000,20,3)]:
        chunks   = make_chunks(n, nc, seed=seed, date_range_days=1095)
        expected = naive_run(chunks)
        got      = fn(chunks)
        ng, ne   = norm(got), norm(expected)
        desc     = f"randomized n={n:,} chunks={nc} seed={seed}"
        if ng == ne:
            print(f"  PASS  {desc}")
            passed += 1
        else:
            bad = [(s, ne[s], ng.get(s)) for s in ne if ng.get(s) != ne[s]]
            print(f"  FAIL  {desc}  ({len(bad)} store(s) wrong)")
            for s, ex, got_s in bad[:2]:
                print(f"    {s}: expected {ex}")
                print(f"         got      {got_s}")
            failed += 1

    print(f"\n  {passed} passed, {failed} failed")
    return failed == 0


def run_bench(fn, label):
    print(f"\n{'='*60}\nBenchmark: {label}")
    print(f"  {BENCH_N_RECORDS:,} records | {BENCH_N_CHUNKS} chunks | "
          f"{BENCH_DATE_RANGE}-day range | threshold {SPEED_THRESHOLD}s\n{'='*60}")
    chunks = make_chunks(BENCH_N_RECORDS, BENCH_N_CHUNKS, seed=99,
                         date_range_days=BENCH_DATE_RANGE)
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
    parser.add_argument("--bench",     action="store_true")
    parser.add_argument("--target",    default=None,                  help="path to solution")
    parser.add_argument("--baseline",  action="store_true",           help="test pipeline.py")
    parser.add_argument("--ref",       action="store_true",           help="test reference_pipeline.py")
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
