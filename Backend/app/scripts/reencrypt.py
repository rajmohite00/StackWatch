"""Re-encrypt Fernet-encrypted database fields under the primary ENCRYPTION_KEYS key."""

from __future__ import annotations

from app.core.crypto import _get_multi_fernet


def main() -> int:
    # Validate MultiFernet configuration; table rotation columns are added in Phases 3-4.
    _get_multi_fernet()
    print("Encryption keys validated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
