"""add deal handover

Revision ID: 0026
Revises: 0025
"""
from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('deals', sa.Column('handover', sa.String(length=10), server_default='collect', nullable=False))


def downgrade() -> None:
    op.drop_column('deals', 'handover')
