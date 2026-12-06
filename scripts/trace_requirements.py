"""Check PRD acceptance criteria coverage across Backend and Frontend tests."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PRD_PATH = Path("MD_Files/docs/02-PRD.md")
TEST_ROOTS = [Path("Backend/tests"), Path("Frontend/e2e"), Path("Frontend/tests")]
AC_PATTERN = re.compile(r"\bAC-(\d{2}\.\d+)\b")


def extract_acceptance_criteria(prd_text: str) -> list[str]:
    """Return sorted unique acceptance criteria IDs from the PRD."""
    return sorted({f"AC-{match}" for match in AC_PATTERN.findall(prd_text)})


def find_covered_criteria() -> set[str]:
    """Scan test files for AC-xx.y or ac_xx_y references."""
    covered: set[str] = set()
    for root in TEST_ROOTS:
        if not root.exists():
            continue
        for file_path in root.rglob("*"):
            if not file_path.is_file():
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r"AC[-_](\d{2})[._](\d+)", text, re.IGNORECASE):
                covered.add(f"AC-{match.group(1)}.{match.group(2)}")
    return covered


def main() -> int:
    if not PRD_PATH.exists():
        print(f"PRD not found at {PRD_PATH}", file=sys.stderr)
        return 1

    all_ac = extract_acceptance_criteria(PRD_PATH.read_text(encoding="utf-8"))
    covered = find_covered_criteria()
    missing = [ac for ac in all_ac if ac not in covered]

    print(f"Total PRD acceptance criteria: {len(all_ac)}, covered: {len(all_ac) - len(missing)}")
    if missing:
        print("Uncovered acceptance criteria:", ", ".join(missing))
        return 1 if "--strict" in sys.argv else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
