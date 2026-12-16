"""add origin names

Revision ID: 0025
Revises: 0024
"""
from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('listings', sa.Column('origin_name', sa.String(length=120), server_default='', nullable=False))
    op.add_column('signals', sa.Column('origin_name', sa.String(length=120), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('signals', 'origin_name')
    op.drop_column('listings', 'origin_name')
