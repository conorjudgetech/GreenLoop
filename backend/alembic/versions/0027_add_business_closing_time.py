"""add business closing time

Revision ID: 0027
Revises: 0026
"""
from alembic import op
import sqlalchemy as sa


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('closes_at', sa.String(length=5), nullable=True))


def downgrade() -> None:
    op.drop_column('businesses', 'closes_at')
