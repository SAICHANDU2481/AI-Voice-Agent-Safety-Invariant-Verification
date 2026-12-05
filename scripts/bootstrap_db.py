"""Initialize database schema and seed baseline RBAC, agents, invariants, and policy."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from app.database.init_db import init_database_sync
from app.main import app


def main() -> None:
    init_database_sync(seed_defaults=True)
    print(f"BACKEND_INIT_OK routes={len(app.routes)}")


if __name__ == "__main__":
    main()
