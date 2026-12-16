"""add bin rules

Revision ID: 0018
Revises: 0017
"""
from alembic import op
import sqlalchemy as sa


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('rules', sa.Column('auto_list_signals', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('rules', sa.Column('bin_full_kg', sa.Float(), server_default='20', nullable=False))


def downgrade() -> None:
    op.drop_column('rules', 'bin_full_kg')
    op.drop_column('rules', 'auto_list_signals')
