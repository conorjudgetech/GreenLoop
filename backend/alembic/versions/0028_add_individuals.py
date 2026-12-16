"""add individuals

Revision ID: 0028
Revises: 0027
"""
from alembic import op
import sqlalchemy as sa


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('bag_orders', schema=None) as batch_op:
        batch_op.add_column(sa.Column('business_id', sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f('ix_bag_orders_business_id'), ['business_id'], unique=False)
        batch_op.create_foreign_key('fk_bag_orders_business_id', 'businesses', ['business_id'], ['id'])

    with op.batch_alter_table('businesses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('address', sa.String(length=200), nullable=True))

def downgrade() -> None:
    with op.batch_alter_table('businesses', schema=None) as batch_op:
        batch_op.drop_column('address')

    with op.batch_alter_table('bag_orders', schema=None) as batch_op:
        batch_op.drop_constraint('fk_bag_orders_business_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_bag_orders_business_id'))
        batch_op.drop_column('business_id')
