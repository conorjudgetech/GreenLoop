"""add deal approvals payment and handover

Revision ID: 0010
Revises: 0009

"""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deals", sa.Column("seller_approved_at", sa.DateTime(), nullable=True))
    op.add_column("deals", sa.Column("buyer_approved_at", sa.DateTime(), nullable=True))
    op.add_column("deals", sa.Column("payment_ref", sa.String(length=100), nullable=True))
    op.add_column("deals", sa.Column("pass_code", sa.String(length=4), nullable=True))
    op.add_column("deals", sa.Column("completed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("deals", "completed_at")
    op.drop_column("deals", "pass_code")
    op.drop_column("deals", "payment_ref")
    op.drop_column("deals", "buyer_approved_at")
    op.drop_column("deals", "seller_approved_at")
