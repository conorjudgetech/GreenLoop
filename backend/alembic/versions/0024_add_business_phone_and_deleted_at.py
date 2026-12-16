"""add business phone and deleted at

Revision ID: 0024
Revises: 0023
"""
from alembic import op
import sqlalchemy as sa


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('phone', sa.String(length=40), nullable=True))
    op.add_column('businesses', sa.Column('deleted_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('businesses', 'deleted_at')
    op.drop_column('businesses', 'phone')
