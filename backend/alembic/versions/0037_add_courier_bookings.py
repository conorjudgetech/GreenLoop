"""add courier bookings

Revision ID: 0037
Revises: 0036
"""
from alembic import op
import sqlalchemy as sa


revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('courier_bookings',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('deal_id', sa.String(length=36), nullable=False),
    sa.Column('job_id', sa.String(length=64), nullable=False),
    sa.Column('delivery_id', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('price_cents', sa.Integer(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('pickup_eta', sa.DateTime(), nullable=True),
    sa.Column('delivery_eta', sa.DateTime(), nullable=True),
    sa.Column('tracker_url', sa.String(length=255), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['deal_id'], ['deals.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_courier_bookings_deal_id'), 'courier_bookings', ['deal_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_courier_bookings_deal_id'), table_name='courier_bookings')
    op.drop_table('courier_bookings')
