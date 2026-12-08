#!/usr/bin/env python
"""Initialize SQLite database with all tables and seed data."""

import os
import sys
from uuid import uuid4

# Force SQLite before anything else
if os.getenv("APP_ENV") == "production":
    os.environ["DATABASE_URL"] = "sqlite:////data/stackwatch.db"
else:
    os.environ["DATABASE_URL"] = "sqlite:///./stackwatch.db"

# Add Backend to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    print(f"[init_sqlite_db] Using DATABASE_URL: {os.environ.get('DATABASE_URL')}")
    
    # Import app to trigger model registration
    print("[init_sqlite_db] Loading application models...")
    import app.main  # This triggers all model imports through FastAPI
    
    from app.core.db import Base, get_engine, session_scope
    from app.modules.users.models import User
    from argon2 import PasswordHasher
    
    engine = get_engine()
    
    print("[init_sqlite_db] Creating SQLite database tables...")
    Base.metadata.create_all(engine)
    print("[init_sqlite_db] ✓ Tables created successfully")
    
    # Add seed user for testing
    print("[init_sqlite_db] Adding seed user...")
    with session_scope() as db:
        # Check if user exists
        existing_user = db.query(User).filter_by(email="test@example.com").first()
        if not existing_user:
            ph = PasswordHasher()
            test_user = User(
                id=uuid4(),
                email="test@example.com",
                password_hash=ph.hash("Test123!@#"),
                full_name="Test User",
                is_active=True,
            )
            db.add(test_user)
            db.commit()
            print("[init_sqlite_db] ✓ Seed user created (test@example.com / Test123!@#)")
        else:
            print("[init_sqlite_db] ✓ Seed user already exists")
    
    print("[init_sqlite_db] ✓ Database initialized successfully")
    
except Exception as e:
    print(f"[init_sqlite_db] ✗ Failed to initialize database: {e}", file=sys.stderr)
    import traceback
    traceback.print_exc()
    sys.exit(1)
