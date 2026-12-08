#!/usr/bin/env python
"""Initialize SQLite database with all tables."""

import os
import sys

# Force SQLite before anything else
if os.getenv("APP_ENV") == "production":
    os.environ["DATABASE_URL"] = "sqlite:////data/stackwatch.db"
else:
    os.environ["DATABASE_URL"] = "sqlite:///./stackwatch.db"

# Add Backend to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from app.core.db import Base, get_engine
    
    print(f"[init_sqlite_db] Using DATABASE_URL: {os.environ.get('DATABASE_URL')}")
    engine = get_engine()
    
    print("[init_sqlite_db] Creating SQLite database tables...")
    Base.metadata.create_all(engine)
    print("[init_sqlite_db] ✓ Database initialized successfully")
    
except Exception as e:
    print(f"[init_sqlite_db] ✗ Failed to initialize database: {e}", file=sys.stderr)
    import traceback
    traceback.print_exc()
    sys.exit(1)
