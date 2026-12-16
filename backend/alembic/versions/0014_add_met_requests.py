"""add met requests

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('deals', sa.Column('want_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_deals_want_id'), 'deals', ['want_id'], unique=False)
    op.add_column('wants', sa.Column('quantity', sa.Integer(), nullable=True))
    op.add_column('wants', sa.Column('met_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('wants', 'met_at')
    op.drop_column('wants', 'quantity')
    op.drop_index(op.f('ix_deals_want_id'), table_name='deals')
    op.drop_column('deals', 'want_id')
