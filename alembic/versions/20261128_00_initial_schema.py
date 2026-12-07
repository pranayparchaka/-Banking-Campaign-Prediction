"""Create the BankingAI operational schema.

Revision ID: 20261128_00_initial_schema
Revises:
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "20261128_00_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("user_id", mysql.INTEGER(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(150), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(30), nullable=False, server_default=sa.text("'campaign_manager'")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", mysql.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("email", name="email"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_ai_ci",
    )

    op.create_table(
        "customers",
        sa.Column("customer_pk", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.String(50), nullable=False),
        sa.Column("age", mysql.TINYINT(unsigned=True), nullable=False),
        sa.Column("job", sa.String(50), nullable=False),
        sa.Column("marital", sa.String(20), nullable=False),
        sa.Column("education", sa.String(50), nullable=False),
        sa.Column("default_status", sa.String(10), nullable=False),
        sa.Column("balance", sa.Numeric(12, 2), nullable=False),
        sa.Column("housing", sa.String(10), nullable=False),
        sa.Column("loan", sa.String(10), nullable=False),
        sa.Column("contact", sa.String(30), nullable=False),
        sa.Column("day", mysql.TINYINT(unsigned=True), nullable=False),
        sa.Column("month", sa.String(10), nullable=False),
        sa.Column("campaign", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("pdays", mysql.INTEGER(), nullable=False),
        sa.Column("previous", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("poutcome", sa.String(30), nullable=False),
        sa.Column("created_at", mysql.TIMESTAMP(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", mysql.TIMESTAMP(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP"), server_onupdate=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("customer_id", name="customer_id"),
        sa.CheckConstraint("age between 18 and 100", name="customers_chk_1"),
        sa.CheckConstraint("day between 1 and 31", name="customers_chk_2"),
        sa.CheckConstraint("campaign >= 1", name="customers_chk_3"),
        sa.CheckConstraint("pdays >= -1", name="customers_chk_4"),
        sa.CheckConstraint("previous >= 0", name="customers_chk_5"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_ai_ci",
    )

    op.create_table(
        "campaigns",
        sa.Column("campaign_id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("campaign_name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'planned'")),
        sa.Column("created_by", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("created_at", mysql.TIMESTAMP(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["created_by"], ["users.user_id"], name="fk_campaign_creator"),
        sa.CheckConstraint("status in ('planned','active','completed','cancelled')", name="campaigns_chk_1"),
        sa.CheckConstraint("end_date is null or start_date is null or end_date >= start_date", name="campaigns_chk_2"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_ai_ci",
    )
    op.create_index("fk_campaign_creator", "campaigns", ["created_by"])

    op.create_table(
        "campaign_customers",
        sa.Column("campaign_customer_id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("campaign_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("customer_pk", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("assignment_status", sa.String(20), nullable=False, server_default=sa.text("'assigned'")),
        sa.Column("assigned_at", mysql.TIMESTAMP(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.campaign_id"], name="fk_cc_campaign", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_pk"], ["customers.customer_pk"], name="fk_cc_customer", ondelete="CASCADE"),
        sa.UniqueConstraint("campaign_id", "customer_pk", name="uq_campaign_customer"),
        sa.CheckConstraint("assignment_status in ('assigned','contacted','completed','removed')", name="campaign_customers_chk_1"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_ai_ci",
    )
    op.create_index("fk_cc_customer", "campaign_customers", ["customer_pk"])

    op.create_table(
        "predictions",
        sa.Column("prediction_id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("customer_pk", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("campaign_id", mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column("predicted_response_class", sa.String(10), nullable=False),
        sa.Column("calibrated_response_probability", sa.Numeric(7, 6), nullable=False),
        sa.Column("raw_ranking_score", sa.Numeric(10, 8), nullable=False),
        sa.Column("priority_category", sa.String(20), nullable=False),
        sa.Column("priority_rank", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("calibration_method", sa.String(30), nullable=False),
        sa.Column("predicted_by", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("predicted_at", mysql.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["customer_pk"], ["customers.customer_pk"], name="fk_prediction_customer"),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.campaign_id"], name="fk_prediction_campaign", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["predicted_by"], ["users.user_id"], name="fk_prediction_user", ondelete="SET NULL"),
        sa.CheckConstraint("predicted_response_class in ('yes','no')", name="predictions_chk_1"),
        sa.CheckConstraint("calibrated_response_probability between 0 and 1", name="predictions_chk_2"),
        sa.CheckConstraint("raw_ranking_score between 0 and 1", name="predictions_chk_3"),
        sa.CheckConstraint("priority_category in ('Very High','High','Medium','Low')", name="predictions_chk_4"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_ai_ci",
    )
    op.create_index("fk_prediction_user", "predictions", ["predicted_by"])
    op.create_index("idx_predictions_customer_time", "predictions", ["customer_pk", "predicted_at"])
    op.create_index("idx_predictions_campaign", "predictions", ["campaign_id"])

    op.create_table(
        "contact_logs",
        sa.Column("contact_log_id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("customer_pk", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("campaign_id", mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column("contacted_by", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("contact_channel", sa.String(20), nullable=False),
        sa.Column("contact_outcome", sa.String(30), nullable=False),
        sa.Column("contact_duration_seconds", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("contacted_at", mysql.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["customer_pk"], ["customers.customer_pk"], name="fk_contact_customer"),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.campaign_id"], name="fk_contact_campaign", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["contacted_by"], ["users.user_id"], name="fk_contact_user", ondelete="SET NULL"),
        sa.CheckConstraint("contact_channel in ('phone','email','sms','other')", name="contact_logs_chk_1"),
        sa.CheckConstraint("contact_outcome in ('connected','not_connected','interested','not_interested','callback_requested','subscribed','other')", name="contact_logs_chk_2"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_ai_ci",
    )
    op.create_index("fk_contact_user", "contact_logs", ["contacted_by"])
    op.create_index("idx_contact_customer_time", "contact_logs", ["customer_pk", "contacted_at"])
    op.create_index("idx_contact_campaign", "contact_logs", ["campaign_id"])


def downgrade() -> None:
    op.drop_table("contact_logs")
    op.drop_table("predictions")
    op.drop_table("campaign_customers")
    op.drop_table("campaigns")
    op.drop_table("customers")
    op.drop_table("users")
