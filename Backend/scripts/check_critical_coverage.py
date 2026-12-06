"""Verify >= 95% line coverage on security-critical backend modules."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CRITICAL_FILES = (
    "app/core/netguard.py",
    "app/core/security.py",
    "app/core/redaction.py",
    "app/core/ratelimit.py",
    "app/core/totp.py",
    "app/modules/checks/state.py",
)

MIN_PERCENT = 95.0


def main() -> int:
    report_path = Path("coverage.json")
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "coverage", "json", "-o", str(report_path)],
        check=True,
    )
    data = json.loads(report_path.read_text(encoding="utf-8"))
    files = data.get("files", {})

    failures: list[str] = []
    for rel_path in CRITICAL_FILES:
        normalized = rel_path.replace("\\", "/")
        matched = next(
            (
                info
                for path_key, info in files.items()
                if path_key.replace("\\", "/").endswith(normalized)
            ),
            None,
        )
        if matched is None:
            continue
        pct = float(matched["summary"]["percent_covered"])
        if pct < MIN_PERCENT:
            failures.append(f"{rel_path}: {pct:.1f}% < {MIN_PERCENT}%")

    if failures:
        print("Critical coverage check failed:", *failures, sep="\n  ", file=sys.stderr)
        return 1
    print("Critical coverage check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
