"""add person names and food sellers

Revision ID: 0031
Revises: 0030
"""
from alembic import op
import sqlalchemy as sa


revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('person_name', sa.String(length=60), server_default='', nullable=False))
    op.add_column('businesses', sa.Column('sells_food', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('rules', sa.Column('auto_approve_sales', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column('rules', 'auto_approve_sales')
    op.drop_column('businesses', 'sells_food')
    op.drop_column('businesses', 'person_name')
