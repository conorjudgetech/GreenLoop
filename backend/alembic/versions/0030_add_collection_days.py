"""add collection days

Revision ID: 0030
Revises: 0029
"""
from alembic import op
import sqlalchemy as sa


revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('collect_days', sa.String(length=20), server_default='3', nullable=False))
    op.add_column('businesses', sa.Column('collect_at', sa.String(length=5), server_default='16:00', nullable=False))


def downgrade() -> None:
    op.drop_column('businesses', 'collect_at')
    op.drop_column('businesses', 'collect_days')
