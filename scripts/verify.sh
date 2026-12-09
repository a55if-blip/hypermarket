#!/usr/bin/env bash
# Reproduce the repository verification matrix.
# Usage: scripts/verify.sh [--quiet]
# Exits non-zero if any suite fails; prints one row per suite.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

QUIET=0
[ "${1:-}" = "--quiet" ] && QUIET=1

# Baseline for the hermeticity gate: a test run must not change the tree.
have_git=0
baseline_status=""
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  have_git=1
  baseline_status=$(git status --porcelain)
fi

failures=0
rows=()
details=()

record() { # name checks ok
  rows+=("$(printf '%-38s %6s checks   %s' "$1" "$2" "$([ "$3" -eq 0 ] && echo PASS || echo FAIL)")")
  [ "$3" -ne 0 ] && failures=$((failures + 1))
  return 0
}

run_python_dir() { # dir
  local dir="$1" total=0 bad=0 failed=0 out p b n code
  for t in "$dir"/test_*.py; do
    [ -e "$t" ] || continue
    out=$(python3 "$t" 2>&1); code=$?
    p=$(printf '%s\n' "$out" | grep -c '^PASS' || true)
    b=$(printf '%s\n' "$out" | grep -c '^FAIL' || true)
    n=$(printf '%s\n' "$out" | sed -n 's/^Ran \([0-9][0-9]*\) tests.*/\1/p' | head -1)
    if [ "$p" -eq 0 ] && [ -n "${n:-}" ]; then p=$n; fi  # unittest suites print no PASS lines
    total=$((total + p))
    bad=$((bad + b))
    if [ "$code" -ne 0 ]; then
      failed=1
      details+=("[$dir/$(basename "$t")] exit $code"$'\n'"$(printf '%s\n' "$out" | tail -20)")
    fi
  done
  record "$dir" "$total" "$failed"
}

echo "== Rust workspace =="
if rust_out=$(cargo test --workspace 2>&1); then rust_failed=0; else rust_failed=1; fi
rust_n=$(printf '%s\n' "$rust_out" | grep -oE 'test result: ok\. [0-9]+ passed' | awk '{s+=$4} END {print s+0}')
[ "$rust_failed" -ne 0 ] && details+=("[cargo test --workspace]"$'\n'"$(printf '%s\n' "$rust_out" | tail -25)")
record "Rust workspace (cargo test)" "$rust_n" "$rust_failed"

for dir in logistics-network tracking aggregator logistics-exceptions demand-planning \
           live-commerce zero-wazan-kernel migrations/postgres payments local-commander research/maldives-online-businesses; do
  run_python_dir "$dir"
done

if guide_out=$(cd organism-guide && npm test 2>&1); then guide_failed=0; else guide_failed=1; fi
guide_n=$(printf '%s\n' "$guide_out" | sed -n 's/^ℹ pass \([0-9][0-9]*\)$/\1/p' | head -1)
[ "$guide_failed" -ne 0 ] && details+=("[organism-guide npm test]"$'\n'"$(printf '%s\n' "$guide_out" | tail -20)")
record "organism-guide (node --test)" "${guide_n:-0}" "$guide_failed"

if scraper_out=$(cd maldives-scraper && python3 tests/test_scraper.py 2>&1); then scraper_failed=0; else scraper_failed=1; fi
scraper_n=$(printf '%s\n' "$scraper_out" | grep -c '^PASS' || true)
[ "$scraper_failed" -ne 0 ] && details+=("[maldives-scraper/tests/test_scraper.py]"$'\n'"$(printf '%s\n' "$scraper_out" | tail -20)")
record "maldives-scraper" "$scraper_n" "$scraper_failed"

# Hermeticity gate: compare the tree with the baseline taken before the run.
if [ "$have_git" -eq 1 ]; then
  final_status=$(git status --porcelain)
  if [ "$final_status" = "$baseline_status" ]; then
    rows+=("$(printf '%-38s %6s checks   %s' "Hermetic working tree" "-" "PASS")")
  else
    rows+=("$(printf '%-38s %6s checks   %s' "Hermetic working tree" "-" "FAIL")")
    failures=$((failures + 1))
    details+=("[non-hermetic test run] the tree changed during verification:"$'\n'"$(diff <(printf '%s\n' "$baseline_status") <(printf '%s\n' "$final_status") | head -20)")
  fi
fi

echo
echo "================ VERIFICATION MATRIX ================"
printf '%s\n' "${rows[@]}"
echo "====================================================="
if [ "$failures" -ne 0 ]; then
  echo "$failures suite(s) FAILED"
  if [ "$QUIET" -eq 0 ]; then
    printf '\n---- failure detail ----\n'
    printf '%s\n' "${details[@]}"
  fi
  exit 1
fi
echo "ALL SUITES PASS"
