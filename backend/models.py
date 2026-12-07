from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import mysql

from backend.database import Base


class User(Base):
    __tablename__ = "users"

    user_id = Column(mysql.INTEGER(unsigned=True), primary_key=True, autoincrement=True)
    full_name = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False, server_default=text("'campaign_manager'"))
    is_active = Column(Boolean, nullable=False, server_default=text("1"))
    created_at = Column(mysql.TIMESTAMP(), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Customer(Base):
    __tablename__ = "customers"

    customer_pk = Column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    customer_id = Column(String(50), unique=True, nullable=False)
    age = Column(mysql.TINYINT(unsigned=True), nullable=False)
    job = Column(String(50), nullable=False)
    marital = Column(String(20), nullable=False)
    education = Column(String(50), nullable=False)
    default_status = Column(String(10), nullable=False)
    balance = Column(Numeric(12, 2), nullable=False)
    housing = Column(String(10), nullable=False)
    loan = Column(String(10), nullable=False)
    contact = Column(String(30), nullable=False)
    day = Column(mysql.TINYINT(unsigned=True), nullable=False)
    month = Column(String(10), nullable=False)
    campaign = Column(mysql.INTEGER(unsigned=True), nullable=False)
    pdays = Column(mysql.INTEGER(), nullable=False)
    previous = Column(mysql.INTEGER(unsigned=True), nullable=False)
    poutcome = Column(String(30), nullable=False)
    created_at = Column(mysql.TIMESTAMP(), nullable=True, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(mysql.TIMESTAMP(), nullable=True, server_default=text("CURRENT_TIMESTAMP"), server_onupdate=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        CheckConstraint("age between 18 and 100", name="customers_chk_1"),
        CheckConstraint("day between 1 and 31", name="customers_chk_2"),
        CheckConstraint("campaign >= 1", name="customers_chk_3"),
        CheckConstraint("pdays >= -1", name="customers_chk_4"),
        CheckConstraint("previous >= 0", name="customers_chk_5"),
    )


class Campaign(Base):
    __tablename__ = "campaigns"

    campaign_id = Column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    campaign_name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, server_default=text("'planned'"))
    created_by = Column(mysql.INTEGER(unsigned=True), ForeignKey("users.user_id", name="fk_campaign_creator"), nullable=False)
    created_at = Column(mysql.TIMESTAMP(), nullable=True, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        Index("fk_campaign_creator", "created_by"),
        CheckConstraint("status in ('planned','active','completed','cancelled')", name="campaigns_chk_1"),
        CheckConstraint("end_date is null or start_date is null or end_date >= start_date", name="campaigns_chk_2"),
    )


class CampaignCustomer(Base):
    __tablename__ = "campaign_customers"

    campaign_customer_id = Column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    campaign_id = Column(mysql.BIGINT(unsigned=True), ForeignKey("campaigns.campaign_id", name="fk_cc_campaign", ondelete="CASCADE"), nullable=False)
    customer_pk = Column(mysql.BIGINT(unsigned=True), ForeignKey("customers.customer_pk", name="fk_cc_customer", ondelete="CASCADE"), nullable=False)
    assignment_status = Column(String(20), nullable=False, server_default=text("'assigned'"))
    assigned_at = Column(mysql.TIMESTAMP(), nullable=True, server_default=text("CURRENT_TIMESTAMP"))
    assigned_to_user_id = Column(
        mysql.INTEGER(unsigned=True),
        ForeignKey("users.user_id", name="fk_campaign_customers_assigned_to_user", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("campaign_id", "customer_pk", name="uq_campaign_customer"),
        Index("fk_cc_customer", "customer_pk"),
        Index("ix_campaign_customers_assigned_to_user_id", "assigned_to_user_id"),
        CheckConstraint("assignment_status in ('assigned','contacted','completed','removed')", name="campaign_customers_chk_1"),
    )


class Prediction(Base):
    __tablename__ = "predictions"

    prediction_id = Column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    customer_pk = Column(mysql.BIGINT(unsigned=True), ForeignKey("customers.customer_pk", name="fk_prediction_customer"), nullable=False)
    campaign_id = Column(mysql.BIGINT(unsigned=True), ForeignKey("campaigns.campaign_id", name="fk_prediction_campaign", ondelete="SET NULL"), nullable=True)
    predicted_response_class = Column(String(10), nullable=False)
    calibrated_response_probability = Column(Numeric(7, 6), nullable=False)
    raw_ranking_score = Column(Numeric(10, 8), nullable=False)
    priority_category = Column(String(20), nullable=False)
    priority_rank = Column(mysql.INTEGER(unsigned=True), nullable=True)
    model_name = Column(String(100), nullable=False)
    calibration_method = Column(String(30), nullable=False)
    predicted_by = Column(mysql.INTEGER(unsigned=True), ForeignKey("users.user_id", name="fk_prediction_user", ondelete="SET NULL"), nullable=True)
    predicted_at = Column(mysql.TIMESTAMP(), nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        Index("fk_prediction_user", "predicted_by"),
        Index("idx_predictions_customer_time", "customer_pk", "predicted_at"),
        Index("idx_predictions_campaign", "campaign_id"),
        CheckConstraint("predicted_response_class in ('yes','no')", name="predictions_chk_1"),
        CheckConstraint("calibrated_response_probability between 0 and 1", name="predictions_chk_2"),
        CheckConstraint("raw_ranking_score between 0 and 1", name="predictions_chk_3"),
        CheckConstraint("priority_category in ('Very High','High','Medium','Low')", name="predictions_chk_4"),
    )


class ContactLog(Base):
    __tablename__ = "contact_logs"

    contact_log_id = Column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    customer_pk = Column(mysql.BIGINT(unsigned=True), ForeignKey("customers.customer_pk", name="fk_contact_customer"), nullable=False)
    campaign_id = Column(mysql.BIGINT(unsigned=True), ForeignKey("campaigns.campaign_id", name="fk_contact_campaign", ondelete="SET NULL"), nullable=True)
    contacted_by = Column(mysql.INTEGER(unsigned=True), ForeignKey("users.user_id", name="fk_contact_user", ondelete="SET NULL"), nullable=True)
    contact_channel = Column(String(20), nullable=False)
    contact_outcome = Column(String(30), nullable=False)
    contact_duration_seconds = Column(mysql.INTEGER(unsigned=True), nullable=True)
    notes = Column(Text, nullable=True)
    contacted_at = Column(mysql.TIMESTAMP(), nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        Index("fk_contact_user", "contacted_by"),
        Index("idx_contact_customer_time", "customer_pk", "contacted_at"),
        Index("idx_contact_campaign", "campaign_id"),
        CheckConstraint("contact_channel in ('phone','email','sms','other')", name="contact_logs_chk_1"),
        CheckConstraint("contact_outcome in ('connected','not_connected','interested','not_interested','callback_requested','subscribed','other')", name="contact_logs_chk_2"),
    )
