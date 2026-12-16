"""add approval rules

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('rules', sa.Column('auto_approve_donations', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('rules', sa.Column('auto_approve_free', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column('rules', 'auto_approve_free')
    op.drop_column('rules', 'auto_approve_donations')
