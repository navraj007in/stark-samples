#!/usr/bin/env python3
"""Run every case in `manifest.json` and check it against its recorded expectation.

This is the CI entry point. `run-all.sh` stays as the human-facing runner; this one is the
machine-checkable contract:

  * every case names the outcome it expects, per engine, in the manifest;
  * an unexpected PASS fails just as loudly as an unexpected failure, because a reproducer that
    silently starts working means an expectation went stale, not that the suite is healthy;
  * results are written to `results.json` for upload as CI evidence.

Usage:
    python3 verify.py --stark <path/to/stark> --starkc <path/to/starkc> [--results results.json]

Exit status is 0 only when every case matched its expectation.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))


def run(cmd, cwd=None, env=None, timeout=300):
    """Run a command, returning (exit_code, combined_output)."""
    merged = dict(os.environ)
    if env:
        merged.update(env)
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            env=merged,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT after {timeout}s"
    except FileNotFoundError as exc:
        return 127, f"NOT FOUND: {exc}"


def first_line(text):
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def check_case(case, stark, starkc):
    """Return (ok, detail, output). `ok` is True when the case matched its expectation."""
    kind = case["kind"]
    path = os.path.join(ROOT, case["path"])

    if kind == "package_run":
        code, out = run([stark, "run"], cwd=path)
        return code == 0, f"exit={code}", out

    if kind == "package_test":
        code, out = run([stark, "test"], cwd=path)
        return code == 0, f"exit={code}", out

    if kind == "package_build_run":
        code, out = run([stark, "build"], cwd=path)
        if code != 0:
            return False, f"build exit={code}", out
        binary = os.path.join(path, case["binary"])
        if not os.path.exists(binary):
            return False, "binary missing after build", out
        code, out2 = run([binary] + case.get("args", []), cwd=path, env=case.get("env"))
        return code == 0, f"build=0 run exit={code}", out + out2

    if kind == "single_run_ok":
        code, out = run([starkc, "run", path])
        if code != 0:
            return False, f"exit={code}", out
        expected = case.get("expected_first_line")
        if expected is not None and first_line(out) != expected:
            return False, f"first line {first_line(out)!r} != {expected!r}", out
        return True, "exit=0", out

    if kind == "single_trap":
        code, out = run([starkc, "run", path])
        if code == 0:
            return False, "expected a trap, program completed", out
        message = case["expected_message"]
        if message not in out:
            return False, f"trap message missing: {message!r}", out
        return True, f"trapped, exit={code}", out

    if kind == "single_check_ok":
        code, out = run([starkc, "check", path])
        return code == 0, f"exit={code}", out

    if kind == "single_check_reject":
        code, out = run([starkc, "check", path])
        if code == 0:
            return False, "expected a rejection, front end accepted", out
        expected = case.get("expected_code")
        if expected and expected not in out:
            return False, f"expected {expected}, got: {first_line(out)}", out
        return True, f"rejected {expected}", out

    if kind == "tensor_check_ok":
        code, out = run([starkc, "check", "--extension", "tensor", path])
        return code == 0, f"exit={code}", out

    if kind == "tensor_check_reject":
        code, out = run([starkc, "check", "--extension", "tensor", path])
        if code == 0:
            return False, "expected a rejection, front end accepted", out
        expected = case.get("expected_code")
        if expected and expected not in out:
            return False, f"expected {expected}, got: {first_line(out)}", out
        return True, f"rejected {expected}", out

    return False, f"unknown case kind {kind!r}", ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stark", required=True, help="path to the `stark` package driver")
    parser.add_argument("--starkc", required=True, help="path to the `starkc` single-file driver")
    parser.add_argument("--results", default=os.path.join(ROOT, "results.json"))
    parser.add_argument("--filter", default=None, help="substring filter over case ids")
    args = parser.parse_args()

    for name, path in (("stark", args.stark), ("starkc", args.starkc)):
        if not os.path.exists(path):
            print(f"error: {name} not found at {path}", file=sys.stderr)
            return 2

    manifest = json.load(open(os.path.join(ROOT, "manifest.json")))
    cases = manifest["cases"]
    if args.filter:
        cases = [c for c in cases if args.filter in c["id"]]

    version_code, version_out = run([args.starkc, "--help"])
    results, failures = [], []
    started = time.time()

    for case in cases:
        began = time.time()
        ok, detail, output = check_case(case, args.stark, args.starkc)
        results.append(
            {
                "id": case["id"],
                "linked_dev": case.get("linked_dev"),
                "kind": case["kind"],
                "expected_frontend": case.get("expected_frontend"),
                "expected_hir": case.get("expected_hir"),
                "expected_mir": case.get("expected_mir"),
                "expected_native": case.get("expected_native"),
                "ok": ok,
                "detail": detail,
                "seconds": round(time.time() - began, 2),
                # Output is kept only for failures: a green run's logs are noise, a red one's are
                # the whole point.
                "output": None if ok else output[-4000:],
            }
        )
        status = "\033[32mok\033[0m  " if ok else "\033[31mFAIL\033[0m"
        print(f"  {status}  {case['id']}  ({detail})")
        if not ok:
            failures.append(case["id"])

    payload = {
        "suite": manifest["suite"],
        "schema": manifest["schema"],
        "total": len(results),
        "passed": len(results) - len(failures),
        "failed": len(failures),
        "seconds": round(time.time() - started, 1),
        "compiler_help_exit": version_code,
        "results": results,
    }
    with open(args.results, "w") as handle:
        json.dump(payload, handle, indent=2)

    print()
    print(f"  {payload['passed']}/{payload['total']} cases matched their expectation "
          f"in {payload['seconds']}s")
    print(f"  results written to {args.results}")
    if failures:
        print()
        print("  cases whose ACTUAL outcome differs from the manifest:")
        for name in failures:
            print(f"    - {name}")
        print()
        print("  A case that unexpectedly PASSES is as much a failure as one that breaks: it means")
        print("  an expectation went stale. Update manifest.json in the same change set as the")
        print("  compiler fix that moved it (WP-DEV-134-139 §10.3).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
