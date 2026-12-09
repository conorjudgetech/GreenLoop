"""add rules

Revision ID: 0007
Revises: 0006

"""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rules",
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("max_distance_km", sa.Integer(), nullable=False),
        sa.Column("charities_first_for_food", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
        ),
        sa.PrimaryKeyConstraint("business_id"),
    )
    op.execute(
        "INSERT INTO rules (business_id, max_distance_km, charities_first_for_food) "
        "SELECT id, 5, TRUE FROM businesses"
    )


def downgrade() -> None:
    op.drop_table("rules")
