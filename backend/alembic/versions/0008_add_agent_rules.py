"""add agent rules

Revision ID: 0008
Revises: 0007

"""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "rules", sa.Column("agent_on", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column(
        "rules", sa.Column("floor_percent", sa.Integer(), server_default="90", nullable=False)
    )
    op.add_column(
        "rules", sa.Column("monthly_budget_cents", sa.Integer(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("rules", "monthly_budget_cents")
    op.drop_column("rules", "floor_percent")
    op.drop_column("rules", "agent_on")
