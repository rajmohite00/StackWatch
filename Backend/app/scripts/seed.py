"""Development database seed script (refuses to run in production)."""

from __future__ import annotations

import sys

from app.core.config import get_settings


def main() -> int:
    settings = get_settings()
    if settings.app_env == "production":
        print("Refusing to run seed script in production.", file=sys.stderr)
        return 1
    print("Phase 0 seed check complete (domain data seeding added in Phases 1-7).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
