"""add listing brand and reasons

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('listings', sa.Column('brand', sa.String(length=60), server_default='', nullable=False))
    op.add_column('listings', sa.Column('condition_reason', sa.String(length=200), server_default='', nullable=False))
    op.add_column('listings', sa.Column('price_reason', sa.String(length=240), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('listings', 'price_reason')
    op.drop_column('listings', 'condition_reason')
    op.drop_column('listings', 'brand')
