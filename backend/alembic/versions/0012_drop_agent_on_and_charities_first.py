"""drop agent on and charities first

Revision ID: 0012
Revises: 0011

"""

import sqlalchemy as sa

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("rules", "charities_first_for_food")
    op.drop_column("rules", "agent_on")


def downgrade() -> None:
    op.add_column(
        "rules", sa.Column("agent_on", sa.BOOLEAN(), server_default=sa.false(), nullable=False)
    )
    op.add_column(
        "rules",
        sa.Column(
            "charities_first_for_food", sa.BOOLEAN(), server_default=sa.true(), nullable=False
        ),
    )
