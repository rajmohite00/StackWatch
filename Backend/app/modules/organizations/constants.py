"""Organization limits and constants."""

from __future__ import annotations

import re

ORG_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$")

INVITATION_EXPIRY_DAYS = 7
