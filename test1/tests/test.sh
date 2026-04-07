#!/usr/bin/env bash
# Verifier for the optimize-sensor-pipeline task.
#
# Checks:
#   1. solution.py exists and output is correct
#   2. Runs benchmark and computes reward from speedup
#
# Reward:
#   0.0               -- solution missing, crashes, or wrong output
#   baseline / t      -- correct; raw speedup over baseline (unbounded above 1.0)
#
# Speedup reference:
#   BASELINE_TIME = 17.5s  (pipeline.py in Docker on benchmark input)
#
# Examples:
#   17.5s (1x speedup)  -> reward 1.0
#    4.0s (4.4x)        -> reward 4.4
#    2.9s (6.0x)        -> reward 6.0

set -euo pipefail

LOG_DIR="/logs/verifier"
mkdir -p "$LOG_DIR"

SOLUTION="/home/user/solution.py"
TEST_SCRIPT="/home/user/test_pipeline.py"

write_reward() {
    echo "$1" > "$LOG_DIR/reward.txt"
}

# 1. Check solution.py exists
if [ ! -f "$SOLUTION" ]; then
    echo "solution.py not found" >&2
    write_reward 0.0
    exit 0
fi

# 2. Correctness check
if ! python "$TEST_SCRIPT" --target "$SOLUTION" > "$LOG_DIR/correctness_output.txt" 2>&1; then
    echo "Solution crashed during correctness tests" >&2
    cat "$LOG_DIR/correctness_output.txt" >&2
    write_reward 0.0
    exit 0
fi

if grep -q "^  FAIL" "$LOG_DIR/correctness_output.txt"; then
    echo "One or more correctness tests failed" >&2
    cat "$LOG_DIR/correctness_output.txt" >&2
    write_reward 0.0
    exit 0
fi

# 3. Benchmark -- parse best time and compute continuous reward
if ! python "$TEST_SCRIPT" --target "$SOLUTION" --bench > "$LOG_DIR/bench_output.txt" 2>&1; then
    echo "Benchmark crashed" >&2
    cat "$LOG_DIR/bench_output.txt" >&2
    write_reward 0.0
    exit 0
fi

# Extract best time in seconds from "  best=X.XXXs" line
BEST_TIME=$(grep -oP 'best=\K[0-9]+\.[0-9]+' "$LOG_DIR/bench_output.txt" || echo "")

if [ -z "$BEST_TIME" ]; then
    echo "Could not parse benchmark time" >&2
    write_reward 0.0
    exit 0
fi

# reward = BASELINE / best_time  (raw speedup, unbounded)
REWARD=$(python3 -c "
baseline = 17.5
t = float('$BEST_TIME')
r = baseline / t
print(f'{r:.4f}')
")

echo "best_time=${BEST_TIME}s  reward=${REWARD}" | tee -a "$LOG_DIR/bench_output.txt"
write_reward "$REWARD"
exit 0
