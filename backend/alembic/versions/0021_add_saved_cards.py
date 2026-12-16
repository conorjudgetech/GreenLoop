"""add saved cards

Revision ID: 0021
Revises: 0020
"""
from alembic import op
import sqlalchemy as sa


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('stripe_customer_id', sa.String(length=80), nullable=True))
    op.add_column('businesses', sa.Column('card_payment_method_id', sa.String(length=80), nullable=True))
    op.add_column('businesses', sa.Column('card_brand', sa.String(length=20), nullable=True))
    op.add_column('businesses', sa.Column('card_last4', sa.String(length=4), nullable=True))


def downgrade() -> None:
    op.drop_column('businesses', 'card_last4')
    op.drop_column('businesses', 'card_brand')
    op.drop_column('businesses', 'card_payment_method_id')
    op.drop_column('businesses', 'stripe_customer_id')
