
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CHECKS = [
    (
        "FULL BACKEND TEST SUITE",
        [sys.executable, "-m", "pytest", "tests", "-q"],
    ),
    (
        "RUFF CODE QUALITY",
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "app",
            "tests",
            "scripts",
            "migrations",
        ],
    ),
    (
        "ALEMBIC MIGRATION HEADS",
        [sys.executable, "-m", "alembic", "heads"],
    ),
]


def main():
    results = []

    print("=" * 65)
    print("TEM-TECH MASTER VALIDATION")
    print("=" * 65)
    print(f"Project: {ROOT}")
    print(f"Python:  {sys.executable}")
    print()

    for name, command in CHECKS:
        print("-" * 65)
        print(f"RUNNING: {name}")
        print("-" * 65)

        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                check=False,
            )
            passed = result.returncode == 0
        except OSError as error:
            print(f"Could not run check: {error}")
            passed = False

        results.append((name, passed))
        print()

    print("=" * 65)
    print("MASTER VALIDATION REPORT")
    print("=" * 65)

    for name, passed in results:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}")

    passed_count = sum(passed for _, passed in results)
    failed_count = len(results) - passed_count

    print("-" * 65)
    print(f"Passed: {passed_count}")
    print(f"Failed: {failed_count}")
    print("=" * 65)

    if failed_count:
        print("VALIDATION FAILED. Review the failed checks above.")
        return 1

    print("ALL MASTER VALIDATION CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
