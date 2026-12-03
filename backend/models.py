from sqlalchemy import (
    Column,
    Index,
    Integer,
    String,
    Boolean,
    Date,
    DateTime,
    Numeric,
    ForeignKey,
    UniqueConstraint,
    text
)
from sqlalchemy.dialects.mysql import INTEGER

from backend.database import Base


# ==========================================
# 1. USER MODEL
# ==========================================

class User(Base):
    __tablename__ = "users"

    user_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    full_name = Column(String(100), nullable=False)

    email = Column(String(150), unique=True, nullable=False)

    password_hash = Column(String(255), nullable=False)

    role = Column(String(30), nullable=False, default="staff")

    is_active = Column(Boolean, nullable=False, default=True)

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )


# ==========================================
# 2. CUSTOMER MODEL
# ==========================================

class Customer(Base):
    __tablename__ = "customers"

    customer_pk = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    customer_id = Column(
        String(50),
        unique=True,
        nullable=False
    )

    age = Column(Integer, nullable=False)

    job = Column(String(100), nullable=False)

    marital = Column(String(50), nullable=False)

    education = Column(String(50), nullable=False)

    default_status = Column(String(10), nullable=False)

    balance = Column(Numeric(12, 2), nullable=False)

    housing = Column(String(10), nullable=False)

    loan = Column(String(10), nullable=False)

    contact = Column(String(50), nullable=False)

    day = Column(Integer, nullable=False)

    month = Column(String(20), nullable=False)

    campaign = Column(Integer, nullable=False)

    pdays = Column(Integer, nullable=False)

    previous = Column(Integer, nullable=False)

    poutcome = Column(String(50), nullable=False)

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )

    updated_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP")
    )
    
    # ==========================================
# 3. CAMPAIGN MODEL
# ==========================================

class Campaign(Base):
    __tablename__ = "campaigns"

    campaign_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    campaign_name = Column(
        String(150),
        nullable=False
    )

    description = Column(
        String(500),
        nullable=True
    )

    start_date = Column(Date, nullable=False)

    end_date = Column(Date, nullable=True)

    status = Column(
        String(30),
        nullable=False,
        default="planned"
    )

    created_by = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False
    )

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )
    
    # ==========================================
# 4. CAMPAIGN CUSTOMER MODEL
# ==========================================

class CampaignCustomer(Base):
    __tablename__ = "campaign_customers"

    campaign_customer_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    campaign_id = Column(
        Integer,
        ForeignKey("campaigns.campaign_id"),
        nullable=False
    )

    customer_pk = Column(
        Integer,
        ForeignKey("customers.customer_pk"),
        nullable=False
    )

    assigned_to_user_id = Column(
        INTEGER(unsigned=True),
        ForeignKey(
            "users.user_id",
            ondelete="SET NULL",
            onupdate="CASCADE",
        ),
        nullable=True,
    )

    assignment_status = Column(
        String(30),
        nullable=False,
        default="assigned"
    )

    assigned_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "customer_pk",
            name="uq_campaign_customer"
        ),
        Index(
            "ix_campaign_customers_assigned_to_user_id",
            "assigned_to_user_id",
        ),
    )
    
    # ==========================================
# 5. PREDICTION MODEL
# ==========================================

class Prediction(Base):
    __tablename__ = "predictions"

    prediction_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    customer_pk = Column(
        Integer,
        ForeignKey("customers.customer_pk"),
        nullable=False
    )

    campaign_id = Column(
        Integer,
        ForeignKey("campaigns.campaign_id"),
        nullable=True
    )

    predicted_response_class = Column(
        String(10),
        nullable=False
    )

    calibrated_response_probability = Column(
        Numeric(10, 8),
        nullable=False
    )

    raw_ranking_score = Column(
        Numeric(10, 8),
        nullable=False
    )

    priority_category = Column(
        String(30),
        nullable=False
    )

    priority_rank = Column(
        Integer,
        nullable=True
    )

    model_name = Column(
        String(150),
        nullable=False
    )

    calibration_method = Column(
        String(50),
        nullable=False
    )

    predicted_by = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=True
    )

    predicted_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )
    
    # ==========================================
# 6. CONTACT LOG MODEL
# ==========================================

class ContactLog(Base):
    __tablename__ = "contact_logs"

    contact_log_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    customer_pk = Column(
        Integer,
        ForeignKey("customers.customer_pk"),
        nullable=False
    )

    campaign_id = Column(
        Integer,
        ForeignKey("campaigns.campaign_id"),
        nullable=True
    )

    contacted_by = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=True
    )

    contact_channel = Column(
        String(50),
        nullable=False
    )

    contact_outcome = Column(
        String(50),
        nullable=False
    )

    contact_duration_seconds = Column(
        Integer,
        nullable=True
    )

    notes = Column(
        String(1000),
        nullable=True
    )

    contacted_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )
