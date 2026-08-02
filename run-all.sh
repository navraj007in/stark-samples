#!/usr/bin/env bash
#
# Run every sample and report pass/fail.
#
#   ./run-all.sh                 use the compiler on PATH, or the default checkout
#   STARKC_DIR=/path ./run-all.sh   point at a different starkc checkout
#
# Samples 01-14, 16 and 17 run under the reference interpreter (`stark run`).
# Sample 13 additionally runs its test suite. Sample 15 needs a native build.
# Sample 18 is the tensor extension, which is checked rather than executed.

set -u

STARKC_DIR="${STARKC_DIR:-$HOME/Documents/GitHub/stark/starkc}"
STARK="$STARKC_DIR/target/release/stark"
STARKC="$STARKC_DIR/target/release/starkc"
ROOT="$(cd "$(dirname "$0")" && pwd)"

if [ ! -x "$STARK" ]; then
    echo "error: $STARK not found."
    echo "Build it first:  (cd $STARKC_DIR && cargo build --release)"
    exit 1
fi

passed=0
failed=0
failures=()

report() {
    local name="$1"
    local status="$2"
    if [ "$status" -eq 0 ]; then
        printf '  \033[32mok\033[0m    %s\n' "$name"
        passed=$((passed + 1))
    else
        printf '  \033[31mFAIL\033[0m  %s\n' "$name"
        failed=$((failed + 1))
        failures+=("$name")
    fi
}

echo "== interpreted samples (stark run) =="
for dir in 01-hello 02-control-flow 03-ownership 04-borrowing 05-data-modelling \
           06-generics 07-traits 08-collections 09-iterators 10-error-handling \
           11-numeric-safety 12-modules 13-testing 14-math 16-algorithms \
           17-expression-evaluator; do
    ( cd "$ROOT/$dir" && "$STARK" run >/dev/null 2>&1 )
    report "$dir  (stark run)" $?
done

echo
echo "== package tests (stark test) =="
( cd "$ROOT/13-testing" && "$STARK" test >/dev/null 2>&1 )
report "13-testing  (stark test)" $?

echo
echo "== trapping programs: each MUST abort =="
for trap_file in "$ROOT"/11-numeric-safety/traps/*.stark; do
    "$STARKC" run "$trap_file" >/dev/null 2>&1
    # A trap is a non-zero exit. Success here means the program did NOT trap.
    if [ $? -ne 0 ]; then
        report "traps/$(basename "$trap_file")  (traps as expected)" 0
    else
        report "traps/$(basename "$trap_file")  (traps as expected)" 1
    fi
done

echo
echo "== native build (stark build) =="
( cd "$ROOT/15-capabilities" && "$STARK" build >/dev/null 2>&1 )
build_status=$?
report "15-capabilities  (stark build)" $build_status
if [ "$build_status" -eq 0 ]; then
    ( cd "$ROOT/15-capabilities" \
        && STARK_SAMPLE_NAME=world ./target/stark/debug/capabilities one two >/dev/null 2>&1 )
    report "15-capabilities  (native run)" $?
fi
( cd "$ROOT/15-capabilities" && "$STARKC" run file-io.stark >/dev/null 2>&1 )
report "15-capabilities  (file-io.stark)" $?

echo
echo "== tensor extension: pipeline checks clean, errors are all rejected =="
"$STARKC" check --extension tensor "$ROOT/18-tensor-shapes/pipeline.stark" >/dev/null 2>&1
report "18-tensor-shapes/pipeline.stark  (accepted)" $?
for bad in "$ROOT"/18-tensor-shapes/errors/*.stark; do
    "$STARKC" check --extension tensor "$bad" >/dev/null 2>&1
    if [ $? -ne 0 ]; then
        report "18-tensor-shapes/errors/$(basename "$bad")  (rejected)" 0
    else
        report "18-tensor-shapes/errors/$(basename "$bad")  (rejected)" 1
    fi
done

echo
echo "-------------------------------------------"
printf 'passed: %d   failed: %d\n' "$passed" "$failed"
if [ "$failed" -ne 0 ]; then
    echo
    echo "failures:"
    for name in "${failures[@]}"; do
        echo "  - $name"
    done
    exit 1
fi
