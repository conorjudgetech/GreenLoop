"""add payouts

Revision ID: 0020
Revises: 0019
"""
from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('stripe_account_id', sa.String(length=80), nullable=True))
    op.add_column('businesses', sa.Column('payouts_ready', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column('businesses', 'payouts_ready')
    op.drop_column('businesses', 'stripe_account_id')
