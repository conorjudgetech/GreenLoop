"""add listing condition

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('listings', sa.Column('condition', sa.String(length=20), server_default='Good', nullable=False))


def downgrade() -> None:
    op.drop_column('listings', 'condition')
