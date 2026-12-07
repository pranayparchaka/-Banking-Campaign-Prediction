"""Pydantic schemas for the banking campaign API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, List, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


CampaignStatus = Literal["planned", "active", "completed", "cancelled"]
AssignmentStatus = Literal["assigned", "contacted", "completed", "removed"]
ContactChannel = Literal["phone", "email", "sms", "other"]
ContactOutcome = Literal[
    "connected",
    "not_connected",
    "interested",
    "not_interested",
    "callback_requested",
    "subscribed",
    "other",
]


class CustomerAttributes(BaseModel):
    """Pre-call customer attributes. Duration and historical y are excluded."""

    model_config = ConfigDict(extra="forbid")

    age: int = Field(..., ge=18, le=100)
    job: str = Field(..., min_length=1)
    marital: str = Field(..., min_length=1)
    education: str = Field(..., min_length=1)
    default: str = Field(..., min_length=1)
    balance: float
    housing: str = Field(..., min_length=1)
    loan: str = Field(..., min_length=1)
    contact: str = Field(..., min_length=1)
    day: int = Field(..., ge=1, le=31)
    month: str = Field(..., min_length=1)
    campaign: int = Field(..., ge=1)
    pdays: int = Field(..., ge=-1)
    previous: int = Field(..., ge=0)
    poutcome: str = Field(..., min_length=1)

    @field_validator("job", "marital", "education", "default", "housing", "loan", "contact", "month", "poutcome")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value


class CustomerPredictionRequest(CustomerAttributes):
    customer_id: str = Field(..., min_length=1)
    campaign_id: int | None = Field(default=None, ge=1)


class CustomerCreate(CustomerPredictionRequest):
    """Validated customer creation payload."""

    campaign_id: int | None = Field(default=None, ge=1)


class CustomerUpdate(CustomerAttributes):
    """Validated customer attributes for a full update.

    The customer_id is taken from the URL and cannot be changed.
    """


class CustomerResponse(CustomerPredictionRequest):
    """Public customer representation using the API field names."""


class CustomerListResponse(BaseModel):
    total: int
    skip: int
    limit: int
    items: List[CustomerResponse]


class CustomerImportRowError(BaseModel):
    row: int
    field: str | None = None
    message: str


class CustomerImportResponse(BaseModel):
    imported_count: int
    assignment_count: int
    rejected_count: int
    errors: List[CustomerImportRowError] = Field(default_factory=list)


class CampaignFields(BaseModel):
    """Shared validated fields for campaign creation and updates."""

    model_config = ConfigDict(extra="forbid")

    campaign_name: str = Field(..., min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=500)
    start_date: date
    end_date: date | None = None
    status: CampaignStatus = "planned"

    @field_validator("campaign_name")
    @classmethod
    def strip_campaign_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("campaign_name must not be blank")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_date_range(self):
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must not be earlier than start_date")
        return self


class CampaignCreate(CampaignFields):
    """Validated campaign creation payload."""

    # Accepted for backward compatibility, but never trusted for authorization.
    created_by: int | None = Field(default=None, ge=1)


class CampaignUpdate(CampaignFields):
    """Validated campaign update payload.

    created_by is intentionally omitted and therefore immutable.
    """


class CampaignResponse(CampaignFields):
    campaign_id: int
    created_by: int
    created_at: datetime | None = None


class CampaignListResponse(BaseModel):
    total: int
    skip: int
    limit: int
    items: List[CampaignResponse]


class AssignmentCreate(BaseModel):
    """Payload for assigning a public customer ID to a campaign."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: int = Field(..., ge=1)
    customer_id: str = Field(..., min_length=1, max_length=50)
    assignment_status: AssignmentStatus = Field(default="assigned", max_length=20)
    assigned_to_user_id: int | None = Field(default=None, ge=1)

    @field_validator("customer_id", "assignment_status", mode="before")
    @classmethod
    def strip_nonempty_values(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("value must not be blank")
        return value


class AssignmentStatusUpdate(BaseModel):
    """Payload for changing only an assignment's status."""

    model_config = ConfigDict(extra="forbid")

    assignment_status: AssignmentStatus = Field(..., max_length=20)
    assigned_to_user_id: int | None = Field(default=None, ge=1)

    @field_validator("assignment_status", mode="before")
    @classmethod
    def strip_assignment_status(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("assignment_status must not be blank")
        return value


class AssignedCustomerResponse(BaseModel):
    campaign_customer_id: int
    customer_id: str
    assignment_status: str
    assigned_to_user_id: int | None = None
    assigned_at: datetime | None = None


class AssignedCampaignResponse(BaseModel):
    campaign_customer_id: int
    campaign_id: int
    campaign_name: str
    description: str | None = None
    start_date: date
    end_date: date | None = None
    status: str
    assignment_status: str
    assigned_to_user_id: int | None = None
    assigned_at: datetime | None = None


class CampaignCustomersResponse(BaseModel):
    campaign_id: int
    total: int
    skip: int
    limit: int
    items: List[AssignedCustomerResponse]


class CustomerCampaignsResponse(BaseModel):
    customer_id: str
    total: int
    skip: int
    limit: int
    items: List[AssignedCampaignResponse]


class ContactCreate(BaseModel):
    """Payload for recording a historical customer contact."""

    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(..., min_length=1, max_length=50)
    campaign_id: int | None = Field(default=None, ge=1)
    contact_channel: ContactChannel = Field(..., max_length=20)
    contact_outcome: ContactOutcome = Field(..., max_length=30)
    contact_duration_seconds: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator(
        "customer_id",
        "contact_channel",
        "contact_outcome",
        mode="before",
    )
    @classmethod
    def strip_required_strings(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("value must not be blank")
        return value

    @field_validator("notes")
    @classmethod
    def strip_notes(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ContactResponse(BaseModel):
    contact_log_id: int
    customer_id: str
    campaign_id: int | None = None
    contacted_by: int | None = None
    contact_channel: str
    contact_outcome: str
    contact_duration_seconds: int | None = None
    notes: str | None = None
    contacted_at: datetime | None = None


class ContactListResponse(BaseModel):
    total: int
    skip: int
    limit: int
    items: List[ContactResponse]


class ContactSummaryResponse(BaseModel):
    total_contacts: int
    distinct_customers: int
    distinct_campaigns: int
    total_duration_seconds: int
    average_duration_seconds: float
    by_channel: dict[str, int]
    by_outcome: dict[str, int]


UserRole = Literal["admin", "campaign_manager", "staff"]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=150)
    password: str = Field(..., min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not value:
            raise ValueError("email must not be blank")
        return value


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    user_id: int
    full_name: str
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime | None = None


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=3, max_length=150)
    password: str = Field(..., min_length=8, max_length=256)
    role: UserRole = "staff"
    is_active: bool = True

    @field_validator("full_name")
    @classmethod
    def strip_full_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("full_name must not be blank")
        return value

    @field_validator("email")
    @classmethod
    def normalize_user_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not value or "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("email must be valid")
        return value


class UserListResponse(BaseModel):
    total: int
    skip: int
    limit: int
    items: List[UserResponse]


class StaffDirectoryItem(BaseModel):
    user_id: int
    full_name: str


class StaffDirectoryResponse(BaseModel):
    total: int
    items: List[StaffDirectoryItem]


class UserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class CustomerPredictionResponse(BaseModel):
    customer_id: str
    predicted_response_class: str
    calibrated_response_probability: float
    raw_ranking_score: float
    priority_category: str
    probability_note: str


class ExplanationContribution(BaseModel):
    feature: str
    value: str | int | float
    contribution: float
    contribution_percentage_points: float
    direction: Literal["positive", "negative"]


class ExplanationResponse(BaseModel):
    status: Literal["available", "unavailable"]
    message: str
    customer_id: str
    calibrated_probability: float | None = None
    baseline_probability: float | None = None
    reconstruction_error: float | None = None
    contributions: List[ExplanationContribution] = Field(default_factory=list)
    positive_contributions: List[ExplanationContribution] = Field(default_factory=list)
    negative_contributions: List[ExplanationContribution] = Field(default_factory=list)


class PrioritizationCustomer(CustomerPredictionRequest):
    pass


class PrioritizedCustomerResponse(BaseModel):
    customer_id: str
    priority_rank: int
    raw_ranking_score: float
    calibrated_response_probability: float
    priority_category: str


MAX_BATCH_CUSTOMERS = 45211


class PrioritizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customers: List[PrioritizationCustomer] = Field(..., min_length=1, max_length=MAX_BATCH_CUSTOMERS)


class PrioritizationResponse(BaseModel):
    ranking_method: str
    probability_method: str
    customers: List[PrioritizedCustomerResponse]


class CapacityAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customers: List[PrioritizationCustomer] = Field(..., min_length=1, max_length=MAX_BATCH_CUSTOMERS)
    capacity_percentage: float = Field(..., ge=1, le=100)


class CapacityAnalysisResponse(BaseModel):
    capacity_percentage: float
    rounding_method: str
    customers_available: int
    customers_selected: int
    average_calibrated_response_probability: float
    expected_responders_estimate: float
    customers: List[PrioritizedCustomerResponse]
    probability_note: str
    ranked_customers: List[PrioritizedCustomerResponse] = Field(default_factory=list)

class PredictionHistoryItem(BaseModel):
    """One saved prediction with its customer information."""

    prediction_id: int
    customer_id: str
    predicted_response_class: str
    calibrated_response_probability: float
    raw_ranking_score: float
    priority_category: str
    model_name: str
    calibration_method: str


class PredictionHistoryResponse(BaseModel):
    """Paginated prediction history response."""

    total: int
    skip: int
    limit: int
    items: List[PredictionHistoryItem]
