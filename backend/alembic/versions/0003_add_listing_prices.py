"""add listing prices

Revision ID: 0003
Revises: 0002

"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "listings", sa.Column("price_cents", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "listings",
        sa.Column("suggested_low_cents", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "listings",
        sa.Column("suggested_high_cents", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("listings", "suggested_high_cents")
    op.drop_column("listings", "suggested_low_cents")
    op.drop_column("listings", "price_cents")
