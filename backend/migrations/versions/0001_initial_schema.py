"""Initial normalized schema for Yubi Voice Safety & Invariant Platform.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.database.session import Base
    from app.models import entities  # noqa: F401

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    from app.database.session import Base
    from app.models import entities  # noqa: F401

    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
