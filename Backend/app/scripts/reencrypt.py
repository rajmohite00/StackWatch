"""Re-encrypt Fernet-encrypted database fields under the primary ENCRYPTION_KEYS key."""

from __future__ import annotations

from sqlalchemy import select

from app.core.crypto import _get_multi_fernet, rotate_token
from app.core.db import session_scope
from app.modules.users.models import User


def main() -> int:
    _get_multi_fernet()
    rotated = 0
    with session_scope() as db:
        users = db.scalars(select(User)).all()
        for user in users:
            if user.totp_secret_encrypted is not None:
                user.totp_secret_encrypted = rotate_token(user.totp_secret_encrypted)
                rotated += 1
            if user.totp_pending_secret_encrypted is not None:
                user.totp_pending_secret_encrypted = rotate_token(
                    user.totp_pending_secret_encrypted
                )
                rotated += 1
    print(f"Encryption keys validated; rotated {rotated} encrypted TOTP field(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
