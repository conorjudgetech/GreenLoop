"""add bags and bag orders

Revision ID: 0022
Revises: 0021
"""
from alembic import op
import sqlalchemy as sa


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('bags',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('business_id', sa.String(length=36), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('price_cents', sa.Integer(), nullable=False),
    sa.Column('worth_cents', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('collect_from', sa.DateTime(), nullable=False),
    sa.Column('collect_to', sa.DateTime(), nullable=False),
    sa.Column('photo_url', sa.String(length=255), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_bags_business_id'), 'bags', ['business_id'], unique=False)
    op.create_index(op.f('ix_bags_status'), 'bags', ['status'], unique=False)
    op.create_table('bag_orders',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('bag_id', sa.String(length=36), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('code', sa.String(length=4), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('payment_ref', sa.String(length=120), nullable=True),
    sa.Column('token', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('paid_at', sa.DateTime(), nullable=True),
    sa.Column('collected_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['bag_id'], ['bags.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('bag_id', 'code'),
    sa.UniqueConstraint('token')
    )
    op.create_index(op.f('ix_bag_orders_bag_id'), 'bag_orders', ['bag_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_bag_orders_bag_id'), table_name='bag_orders')
    op.drop_table('bag_orders')
    op.drop_index(op.f('ix_bags_status'), table_name='bags')
    op.drop_index(op.f('ix_bags_business_id'), table_name='bags')
    op.drop_table('bags')
