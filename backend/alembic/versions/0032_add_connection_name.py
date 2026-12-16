"""add connection name

Revision ID: 0032
Revises: 0031
"""
from alembic import op
import sqlalchemy as sa


revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('connections', sa.Column('name', sa.String(length=60), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('connections', 'name')
