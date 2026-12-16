"""add business points

Revision ID: 0029
Revises: 0028
"""
from alembic import op
import sqlalchemy as sa


revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('lat', sa.Float(), nullable=True))
    op.add_column('businesses', sa.Column('lon', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('businesses', 'lon')
    op.drop_column('businesses', 'lat')
