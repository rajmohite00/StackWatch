#!/usr/bin/env python
"""Initialize SQLite database with all tables."""

import os
import sys

# Force SQLite before anything else
os.environ["DATABASE_URL"] = "sqlite:////data/stackwatch.db"

# Add Backend to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.db import Base, get_engine

def init_db():
    """Create all tables in SQLite database."""
    engine = get_engine()
    
    print("Creating SQLite database tables...")
    Base.metadata.create_all(engine)
    print("✓ Database initialized successfully")

if __name__ == "__main__":
    init_db()
