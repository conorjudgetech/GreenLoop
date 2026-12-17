"""add business faces

Revision ID: 0038
Revises: 0037
"""
from alembic import op
import sqlalchemy as sa


revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('businesses', sa.Column('face_url', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('businesses', 'face_url')
