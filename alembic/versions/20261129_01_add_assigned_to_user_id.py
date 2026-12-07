"""Add nullable staff assignment to campaign customers.

Revision ID: 20261129_01
Revises: 20261128_00_initial_schema
Create Date: 2026-11-29
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "20261129_01"
down_revision = "20261128_00_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "campaign_customers",
        sa.Column(
            "assigned_to_user_id",
            mysql.INTEGER(unsigned=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_campaign_customers_assigned_to_user_id",
        "campaign_customers",
        ["assigned_to_user_id"],
    )
    op.create_foreign_key(
        "fk_campaign_customers_assigned_to_user",
        "campaign_customers",
        "users",
        ["assigned_to_user_id"],
        ["user_id"],
        ondelete="SET NULL",
        onupdate="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_campaign_customers_assigned_to_user",
        "campaign_customers",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_campaign_customers_assigned_to_user_id",
        table_name="campaign_customers",
    )
    op.drop_column(
        "campaign_customers",
        "assigned_to_user_id",
    )
