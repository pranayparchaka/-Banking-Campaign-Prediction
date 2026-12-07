"""FastAPI route definitions."""

import csv
import io

from fastapi import APIRouter, HTTPException, Request, Depends, Query, File, Form, UploadFile
from pydantic import ValidationError
from sqlalchemy import and_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import create_access_token, hash_password, verify_password
from .auth_dependencies import get_current_user, require_roles
from .database import get_db
from .models import Campaign, CampaignCustomer, ContactLog, Customer, Prediction, User

from .schemas import (
    CapacityAnalysisRequest,
    CapacityAnalysisResponse,
    AssignmentCreate,
    AssignmentStatusUpdate,
    AssignedCustomerResponse,
    CampaignCustomersResponse,
    CampaignCreate,
    CampaignListResponse,
    CampaignResponse,
    CampaignStatus,
    CampaignUpdate,
    ContactCreate,
    ContactListResponse,
    ContactResponse,
    ContactSummaryResponse,
    CustomerCampaignsResponse,
    CustomerCreate,
    CustomerImportResponse,
    CustomerListResponse,
    CustomerPredictionRequest,
    CustomerPredictionResponse,
    ExplanationResponse,
    CustomerResponse,
    CustomerUpdate,
    LoginRequest,
    LoginResponse,
    PredictionHistoryItem,
    PredictionHistoryResponse,
    PrioritizationRequest,
    PrioritizationResponse,
    UserCreate,
    StaffDirectoryResponse,
    UserListResponse,
    UserResponse,
    UserStatusUpdate,
)
router = APIRouter(prefix="/api")

CUSTOMER_IMPORT_COLUMNS = (
    "customer_id",
    "age",
    "job",
    "marital",
    "education",
    "default",
    "balance",
    "housing",
    "loan",
    "contact",
    "day",
    "month",
    "campaign",
    "pdays",
    "previous",
    "poutcome",
)
UCI_BANK_MARKETING_COLUMNS = (
    "age", "job", "marital", "education", "default", "balance", "housing",
    "loan", "contact", "day", "month", "duration", "campaign", "pdays",
    "previous", "poutcome", "y",
)
MAX_CUSTOMER_IMPORT_BYTES = 10 * 1024 * 1024
MAX_CUSTOMER_IMPORT_ROWS = 45_211


def services(request: Request):
    return request.app.state.model_service, request.app.state.data_service


def explanation_service(request: Request):
    service = getattr(request.app.state, "explanation_service", None)
    if service is None:
        from .explanation_service import ExplanationService
        from pathlib import Path

        project_root = Path(__file__).resolve().parents[1]
        service = ExplanationService(project_root, request.app.state.model_service)
        request.app.state.explanation_service = service
    return service


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .filter(func.lower(User.email) == payload.email)
        .first()
    )

    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(user.user_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
    }


@router.get("/auth/me", response_model=UserResponse)
def auth_me(current_user: User = Depends(get_current_user)):
    return _user_response(current_user)


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=201,
)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    existing = (
        db.query(User)
        .filter(func.lower(User.email) == payload.email)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Email already exists.")

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)

    try:
        db.commit()
        db.refresh(user)
        return _user_response(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already exists.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="User creation failed.")


@router.get("/users", response_model=UserListResponse)
def list_users(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    query = db.query(User)
    total = query.count()
    users = (
        query
        .order_by(User.user_id)
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [_user_response(user) for user in users],
    }


@router.get("/assignment-staff", response_model=StaffDirectoryResponse)
def list_assignment_staff(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "campaign_manager")),
):
    staff = (
        db.query(User)
        .filter(User.role == "staff", User.is_active.is_(True))
        .order_by(User.full_name, User.user_id)
        .all()
    )
    return {
        "total": len(staff),
        "items": [
            {"user_id": user.user_id, "full_name": user.full_name}
            for user in staff
        ],
    }


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.user_id == current_user.user_id and not payload.is_active:
        raise HTTPException(
            status_code=409,
            detail="Administrators cannot deactivate their own account.",
        )

    if (
        user.role == "admin"
        and user.is_active
        and not payload.is_active
    ):
        active_admins = (
            db.query(User)
            .filter(User.role == "admin", User.is_active.is_(True))
            .count()
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=409,
                detail="The final active administrator cannot be deactivated.",
            )

    user.is_active = payload.is_active
    try:
        db.commit()
        db.refresh(user)
        return _user_response(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="User status update failed.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="User status update failed.")


@router.get("/health")
def health(request: Request):
    model_service, _ = services(request)
    return {
        "status": "ok",
        "application": "Banking Campaign Response Prediction and Contact Prioritization",
        "model_loaded": model_service is not None,
        "calibration_method": model_service.calibration_method,
    }


@router.get("/summary")
def summary(request: Request):
    _, data_service = services(request)
    return data_service.summary()


@router.get("/model-info")
def model_info(request: Request):
    model_service, data_service = services(request)
    return data_service.model_info(model_service.FEATURE_COLUMNS)


def _campaign_response(campaign: Campaign) -> CampaignResponse:
    return CampaignResponse(
        campaign_id=campaign.campaign_id,
        campaign_name=campaign.campaign_name,
        description=campaign.description,
        start_date=campaign.start_date,
        end_date=campaign.end_date,
        status=campaign.status,
        created_by=campaign.created_by,
        created_at=campaign.created_at,
    )


def _assigned_customer_response(
    assignment: CampaignCustomer,
    customer: Customer,
) -> dict:
    return {
        "campaign_customer_id": assignment.campaign_customer_id,
        "customer_id": customer.customer_id,
        "assignment_status": assignment.assignment_status,
        "assigned_to_user_id": assignment.assigned_to_user_id,
        "assigned_at": assignment.assigned_at,
    }


def _assigned_campaign_response(
    assignment: CampaignCustomer,
    campaign: Campaign,
) -> dict:
    return {
        "campaign_customer_id": assignment.campaign_customer_id,
        "campaign_id": campaign.campaign_id,
        "campaign_name": campaign.campaign_name,
        "description": campaign.description,
        "start_date": campaign.start_date,
        "end_date": campaign.end_date,
        "status": campaign.status,
        "assignment_status": assignment.assignment_status,
        "assigned_to_user_id": assignment.assigned_to_user_id,
        "assigned_at": assignment.assigned_at,
    }


def _validate_staff_assignee(
    assigned_to_user_id: int | None,
    db: Session,
) -> None:
    if assigned_to_user_id is None:
        return

    user = (
        db.query(User)
        .filter(User.user_id == assigned_to_user_id)
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Assigned user not found.",
        )
    if user.role != "staff" or not user.is_active:
        raise HTTPException(
            status_code=409,
            detail="Assignments may only be allocated to active staff users.",
        )


def _visible_customer_query(db: Session, current_user: User):
    """Build the customer query allowed for the authenticated role."""
    query = db.query(Customer)
    if current_user.role == "campaign_manager":
        return (
            query.join(
                CampaignCustomer,
                CampaignCustomer.customer_pk == Customer.customer_pk,
            )
            .join(Campaign, Campaign.campaign_id == CampaignCustomer.campaign_id)
            .filter(Campaign.created_by == current_user.user_id)
            .distinct()
        )
    if current_user.role == "staff":
        return (
            query.join(
                CampaignCustomer,
                CampaignCustomer.customer_pk == Customer.customer_pk,
            )
            .filter(
                CampaignCustomer.assigned_to_user_id == current_user.user_id
            )
            .distinct()
        )
    return query


def _visible_campaign_query(db: Session, current_user: User):
    """Build the campaign query allowed for the authenticated role."""
    query = db.query(Campaign)
    if current_user.role == "campaign_manager":
        return query.filter(Campaign.created_by == current_user.user_id)
    if current_user.role == "staff":
        return (
            query.join(
                CampaignCustomer,
                CampaignCustomer.campaign_id == Campaign.campaign_id,
            )
            .filter(
                CampaignCustomer.assigned_to_user_id == current_user.user_id
            )
            .distinct()
        )
    return query


def _manager_customer_scope_is_safe(
    customer_pk: int,
    current_user: User,
    db: Session,
) -> bool:
    """Ensure a manager owns every campaign associated with a customer."""
    owned = (
        db.query(CampaignCustomer)
        .join(Campaign, Campaign.campaign_id == CampaignCustomer.campaign_id)
        .filter(
            CampaignCustomer.customer_pk == customer_pk,
            Campaign.created_by == current_user.user_id,
        )
        .first()
    )
    if owned is None:
        return False

    other_manager = (
        db.query(CampaignCustomer)
        .join(Campaign, Campaign.campaign_id == CampaignCustomer.campaign_id)
        .filter(
            CampaignCustomer.customer_pk == customer_pk,
            Campaign.created_by != current_user.user_id,
        )
        .first()
    )
    return other_manager is None


def _contact_response(contact: ContactLog, customer: Customer) -> ContactResponse:
    return ContactResponse(
        contact_log_id=contact.contact_log_id,
        customer_id=customer.customer_id,
        campaign_id=contact.campaign_id,
        contacted_by=contact.contacted_by,
        contact_channel=contact.contact_channel,
        contact_outcome=contact.contact_outcome,
        contact_duration_seconds=contact.contact_duration_seconds,
        notes=contact.notes,
        contacted_at=contact.contacted_at,
    )


def _apply_contact_scope(query, current_user: User):
    """Apply authorization joins before contact filtering/pagination."""
    if current_user.role == "admin":
        return query

    query = query.join(
        Campaign,
        ContactLog.campaign_id == Campaign.campaign_id,
    )
    if current_user.role == "campaign_manager":
        return query.filter(Campaign.created_by == current_user.user_id)

    return query.join(
        CampaignCustomer,
        and_(
            CampaignCustomer.campaign_id == ContactLog.campaign_id,
            CampaignCustomer.customer_pk == ContactLog.customer_pk,
            CampaignCustomer.assigned_to_user_id == current_user.user_id,
        ),
    )


def _contact_customer_visible(
    customer_pk: int,
    current_user: User,
    db: Session,
) -> bool:
    if current_user.role == "admin":
        return True

    query = (
        db.query(CampaignCustomer)
        .join(Campaign, Campaign.campaign_id == CampaignCustomer.campaign_id)
        .filter(CampaignCustomer.customer_pk == customer_pk)
    )
    if current_user.role == "campaign_manager":
        query = query.filter(Campaign.created_by == current_user.user_id)
    else:
        query = query.filter(
            CampaignCustomer.assigned_to_user_id == current_user.user_id
        )
    return query.first() is not None


def _contact_campaign_visible(
    campaign_id: int,
    current_user: User,
    db: Session,
) -> bool:
    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )

    if campaign is None:
        return False

    if current_user.role == "admin":
        return True

    if current_user.role == "campaign_manager":
        return campaign.created_by == current_user.user_id

    if current_user.role == "staff":
        return (
            db.query(CampaignCustomer)
            .filter(
                CampaignCustomer.campaign_id == campaign_id,
                CampaignCustomer.assigned_to_user_id == current_user.user_id,
            )
            .first()
            is not None
        )

    return False


def _apply_prediction_scope(query, current_user: User):
    """Apply authorization joins before prediction filtering/pagination."""
    if current_user.role == "admin":
        return query

    query = query.join(
        Campaign,
        Prediction.campaign_id == Campaign.campaign_id,
    )
    if current_user.role == "campaign_manager":
        return query.filter(Campaign.created_by == current_user.user_id)

    return query.join(
        CampaignCustomer,
        and_(
            CampaignCustomer.campaign_id == Prediction.campaign_id,
            CampaignCustomer.customer_pk == Prediction.customer_pk,
            CampaignCustomer.assigned_to_user_id == current_user.user_id,
        ),
    )


def _prediction_customer_input(
    customer: Customer,
    campaign_id: int | None,
) -> CustomerPredictionRequest:
    """Build model input from stored customer attributes."""
    return CustomerPredictionRequest(
        customer_id=customer.customer_id,
        campaign_id=campaign_id,
        age=customer.age,
        job=customer.job,
        marital=customer.marital,
        education=customer.education,
        default=customer.default_status,
        balance=float(customer.balance),
        housing=customer.housing,
        loan=customer.loan,
        contact=customer.contact,
        day=customer.day,
        month=customer.month,
        campaign=customer.campaign,
        pdays=customer.pdays,
        previous=customer.previous,
        poutcome=customer.poutcome,
    )


def _authorized_prediction_customer(
    customer_id: str,
    campaign_id: int | None,
    current_user: User,
    db: Session,
) -> Customer:
    customer = (
        _visible_customer_query(db, current_user)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    if current_user.role == "admin":
        if campaign_id is not None:
            campaign = (
                db.query(Campaign)
                .filter(Campaign.campaign_id == campaign_id)
                .first()
            )
            if campaign is None:
                raise HTTPException(status_code=404, detail="Campaign not found.")
            assignment = (
                db.query(CampaignCustomer)
                .filter(
                    CampaignCustomer.campaign_id == campaign_id,
                    CampaignCustomer.customer_pk == customer.customer_pk,
                )
                .first()
            )
            if assignment is None:
                raise HTTPException(status_code=409, detail="Customer is not assigned to the supplied campaign.")
        return customer
    if campaign_id is None:
        raise HTTPException(status_code=422, detail="campaign_id is required for this role.")
    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    assignment = (
        db.query(CampaignCustomer)
        .filter(
            CampaignCustomer.campaign_id == campaign_id,
            CampaignCustomer.customer_pk == customer.customer_pk,
        )
        .first()
    )
    if assignment is None:
        raise HTTPException(status_code=409, detail="Customer is not assigned to the supplied campaign.")
    if current_user.role == "campaign_manager" and campaign.created_by != current_user.user_id:
        raise HTTPException(status_code=403, detail="Campaign manager is not authorized for this campaign.")
    if current_user.role == "staff" and assignment.assigned_to_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Staff user is not assigned to this customer and campaign.")
    return customer


def _validate_batch_scope(
    customers: list,
    current_user: User,
    db: Session,
) -> None:
    """Authorize every batch item before any model inference begins."""
    if current_user.role == "staff":
        raise HTTPException(
            status_code=403,
            detail="Staff users cannot run batch prioritization or capacity analysis.",
        )
    if current_user.role == "admin":
        return

    for customer_input in customers:
        campaign_id = customer_input.campaign_id
        if campaign_id is None:
            raise HTTPException(
                status_code=422,
                detail="campaign_id is required for campaign manager batch operations.",
            )

        campaign = (
            db.query(Campaign)
            .filter(Campaign.campaign_id == campaign_id)
            .first()
        )
        if campaign is None:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        if campaign.created_by != current_user.user_id:
            raise HTTPException(
                status_code=403,
                detail="Campaign manager is not authorized for this campaign.",
            )

        customer = (
            db.query(Customer)
            .filter(Customer.customer_id == customer_input.customer_id)
            .first()
        )
        if customer is None:
            raise HTTPException(status_code=404, detail="Customer not found.")

        assignment = (
            db.query(CampaignCustomer)
            .filter(
                CampaignCustomer.campaign_id == campaign_id,
                CampaignCustomer.customer_pk == customer.customer_pk,
            )
            .first()
        )
        if assignment is None:
            raise HTTPException(
                status_code=409,
                detail="Customer is not assigned to the supplied campaign.",
            )
    if campaign is None:
        return False
    if current_user.role == "campaign_manager":
        return campaign.created_by == current_user.user_id
    return (
        db.query(CampaignCustomer)
        .filter(
            CampaignCustomer.campaign_id == campaign_id,
            CampaignCustomer.assigned_to_user_id == current_user.user_id,
        )
        .first()
        is not None
    )


def _validate_contact_filters(
    customer_id: str | None,
    campaign_id: int | None,
    current_user: User,
    db: Session,
) -> tuple[Customer | None, Campaign | None]:
    customer = None
    campaign = None

    if customer_id is not None:
        customer = (
            db.query(Customer)
            .filter(Customer.customer_id == customer_id)
            .first()
        )
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found.")
        if not _contact_customer_visible(customer.customer_pk, current_user, db):
            raise HTTPException(status_code=404, detail="Customer not found.")

    if campaign_id is not None:
        campaign = (
            db.query(Campaign)
            .filter(Campaign.campaign_id == campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        if not _contact_campaign_visible(campaign.campaign_id, current_user, db):
            raise HTTPException(status_code=404, detail="Campaign not found.")

    return customer, campaign


@router.post(
    "/contacts",
    response_model=ContactResponse,
    status_code=201,
)
def create_contact(
    payload: ContactCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = (
        db.query(Customer)
        .filter(Customer.customer_id == payload.customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    campaign = None
    if payload.campaign_id is not None:
        campaign = (
            db.query(Campaign)
            .filter(Campaign.campaign_id == payload.campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found.")

        assignment = None
        if current_user.role in {"campaign_manager", "staff"}:
            assignment = (
                db.query(CampaignCustomer)
                .filter(
                    CampaignCustomer.campaign_id == payload.campaign_id,
                    CampaignCustomer.customer_pk == customer.customer_pk,
                )
                .first()
            )
            if not assignment:
                raise HTTPException(
                    status_code=409,
                    detail="Customer is not assigned to the supplied campaign.",
                )

        if current_user.role == "campaign_manager":
            if campaign.created_by != current_user.user_id:
                raise HTTPException(
                    status_code=403,
                    detail="Campaign manager is not authorized for this campaign.",
                )
        elif current_user.role == "staff":
            if assignment.assigned_to_user_id != current_user.user_id:
                raise HTTPException(
                    status_code=403,
                    detail="Staff user is not assigned to this customer and campaign.",
                )
    elif current_user.role != "admin":
        raise HTTPException(
            status_code=422,
            detail="campaign_id is required for this role.",
        )

    if current_user.role == "campaign_manager" and campaign is None:
        raise HTTPException(
            status_code=422,
            detail="campaign_id is required for campaign manager contacts.",
        )
    if current_user.role == "staff" and campaign is None:
        raise HTTPException(
            status_code=422,
            detail="campaign_id is required for staff contacts.",
        )

    contact = ContactLog(
        customer_pk=customer.customer_pk,
        campaign_id=payload.campaign_id,
        contacted_by=current_user.user_id,
        contact_channel=payload.contact_channel,
        contact_outcome=payload.contact_outcome,
        contact_duration_seconds=payload.contact_duration_seconds,
        notes=payload.notes,
    )
    db.add(contact)

    try:
        db.commit()
        db.refresh(contact)
        return _contact_response(contact, customer)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Contact record violates a database constraint.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Contact record creation failed.")


@router.get("/contacts/summary", response_model=ContactSummaryResponse)
def contact_summary(
    customer_id: str | None = Query(default=None, min_length=1),
    campaign_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer, campaign = _validate_contact_filters(
        customer_id, campaign_id, current_user, db
    )

    query = _apply_contact_scope(db.query(ContactLog), current_user)
    if customer is not None:
        query = query.filter(ContactLog.customer_pk == customer.customer_pk)
    if campaign is not None:
        query = query.filter(ContactLog.campaign_id == campaign.campaign_id)

    total_contacts = query.count()
    distinct_customers = query.with_entities(
        func.count(func.distinct(ContactLog.customer_pk))
    ).scalar() or 0
    distinct_campaigns = query.with_entities(
        func.count(func.distinct(ContactLog.campaign_id))
    ).scalar() or 0
    total_duration = query.with_entities(
        func.coalesce(func.sum(ContactLog.contact_duration_seconds), 0)
    ).scalar() or 0
    average_duration = query.with_entities(
        func.avg(ContactLog.contact_duration_seconds)
    ).scalar()

    channel_rows = (
        query.with_entities(
            ContactLog.contact_channel,
            func.count(ContactLog.contact_log_id),
        )
        .group_by(ContactLog.contact_channel)
        .all()
    )
    outcome_rows = (
        query.with_entities(
            ContactLog.contact_outcome,
            func.count(ContactLog.contact_log_id),
        )
        .group_by(ContactLog.contact_outcome)
        .all()
    )

    return {
        "total_contacts": total_contacts,
        "distinct_customers": int(distinct_customers),
        "distinct_campaigns": int(distinct_campaigns),
        "total_duration_seconds": int(total_duration),
        "average_duration_seconds": float(average_duration or 0),
        "by_channel": {channel: count for channel, count in channel_rows},
        "by_outcome": {outcome: count for outcome, count in outcome_rows},
    }


@router.get("/contacts", response_model=ContactListResponse)
def list_contacts(
    customer_id: str | None = Query(default=None, min_length=1),
    campaign_id: int | None = Query(default=None, ge=1),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer, campaign = _validate_contact_filters(
        customer_id, campaign_id, current_user, db
    )

    query = (
        db.query(ContactLog, Customer)
        .join(Customer, ContactLog.customer_pk == Customer.customer_pk)
    )
    query = _apply_contact_scope(query, current_user)
    if customer is not None:
        query = query.filter(ContactLog.customer_pk == customer.customer_pk)
    if campaign is not None:
        query = query.filter(ContactLog.campaign_id == campaign.campaign_id)

    total = query.count()
    records = (
        query
        .order_by(ContactLog.contacted_at.desc(), ContactLog.contact_log_id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            _contact_response(contact, customer_record)
            for contact, customer_record in records
        ],
    }


@router.get("/contacts/{contact_log_id}", response_model=ContactResponse)
def get_contact(
    contact_log_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = (
        db.query(ContactLog, Customer)
        .join(Customer, ContactLog.customer_pk == Customer.customer_pk)
    )
    record = _apply_contact_scope(record, current_user).filter(
        ContactLog.contact_log_id == contact_log_id
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Contact record not found.")

    contact, customer = record
    return _contact_response(contact, customer)


@router.get("/customers/{customer_id}/contacts", response_model=ContactListResponse)
def list_customer_contacts(
    customer_id: str,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = (
        db.query(Customer)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    query = (
        db.query(ContactLog, Customer)
        .join(Customer, ContactLog.customer_pk == Customer.customer_pk)
        .filter(ContactLog.customer_pk == customer.customer_pk)
    )
    query = _apply_contact_scope(query, current_user)
    if not _contact_customer_visible(customer.customer_pk, current_user, db):
        raise HTTPException(status_code=404, detail="Customer not found.")
    total = query.count()
    records = (
        query
        .order_by(ContactLog.contacted_at.desc(), ContactLog.contact_log_id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            _contact_response(contact, customer_record)
            for contact, customer_record in records
        ],
    }


@router.get("/campaigns/{campaign_id}/contacts", response_model=ContactListResponse)
def list_campaign_contacts(
    campaign_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    if not _contact_campaign_visible(campaign_id, current_user, db):
        raise HTTPException(status_code=404, detail="Campaign not found.")

    query = (
        db.query(ContactLog, Customer)
        .join(Customer, ContactLog.customer_pk == Customer.customer_pk)
        .filter(ContactLog.campaign_id == campaign_id)
    )
    query = _apply_contact_scope(query, current_user)
    total = query.count()
    records = (
        query
        .order_by(ContactLog.contacted_at.desc(), ContactLog.contact_log_id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            _contact_response(contact, customer)
            for contact, customer in records
        ],
    }


@router.post(
    "/campaign-assignments",
    response_model=AssignedCustomerResponse,
    status_code=201,
)
def create_campaign_assignment(
    payload: AssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == payload.campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    if (
        current_user.role == "campaign_manager"
        and campaign.created_by != current_user.user_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Campaign manager is not authorized for this campaign.",
        )

    customer = (
        db.query(Customer)
        .filter(Customer.customer_id == payload.customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    _validate_staff_assignee(payload.assigned_to_user_id, db)

    existing = (
        db.query(CampaignCustomer)
        .filter(
            CampaignCustomer.campaign_id == payload.campaign_id,
            CampaignCustomer.customer_pk == customer.customer_pk,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Customer is already assigned to this campaign.")

    assignment = CampaignCustomer(
        campaign_id=campaign.campaign_id,
        customer_pk=customer.customer_pk,
        assignment_status=payload.assignment_status,
        assigned_to_user_id=payload.assigned_to_user_id,
    )
    db.add(assignment)

    try:
        db.commit()
        db.refresh(assignment)
        return _assigned_customer_response(assignment, customer)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Customer is already assigned to this campaign.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Campaign assignment creation failed.")


@router.get("/campaigns/{campaign_id}/customers", response_model=CampaignCustomersResponse)
def list_campaign_customers(
    campaign_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    if (
        current_user.role == "campaign_manager"
        and campaign.created_by != current_user.user_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Campaign manager is not authorized for this campaign.",
        )

    query = (
        db.query(CampaignCustomer, Customer)
        .join(Customer, CampaignCustomer.customer_pk == Customer.customer_pk)
        .filter(CampaignCustomer.campaign_id == campaign_id)
    )
    if current_user.role == "staff":
        query = query.filter(
            CampaignCustomer.assigned_to_user_id == current_user.user_id
        )
    total = query.count()
    records = (
        query.order_by(CampaignCustomer.campaign_customer_id)
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "campaign_id": campaign_id,
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            _assigned_customer_response(assignment, customer)
            for assignment, customer in records
        ],
    }


@router.get("/customers/{customer_id}/campaigns", response_model=CustomerCampaignsResponse)
def list_customer_campaigns(
    customer_id: str,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = (
        db.query(Customer)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    query = (
        db.query(CampaignCustomer, Campaign)
        .join(Campaign, CampaignCustomer.campaign_id == Campaign.campaign_id)
        .filter(CampaignCustomer.customer_pk == customer.customer_pk)
    )
    if current_user.role == "campaign_manager":
        query = query.filter(Campaign.created_by == current_user.user_id)
    elif current_user.role == "staff":
        query = query.filter(
            CampaignCustomer.assigned_to_user_id == current_user.user_id
        )
    total = query.count()
    records = (
        query.order_by(CampaignCustomer.campaign_customer_id)
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "customer_id": customer_id,
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            _assigned_campaign_response(assignment, campaign)
            for assignment, campaign in records
        ],
    }


@router.patch(
    "/campaign-assignments/{campaign_customer_id}",
    response_model=AssignedCustomerResponse,
)
def update_campaign_assignment(
    campaign_customer_id: int,
    payload: AssignmentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    assignment = (
        db.query(CampaignCustomer)
        .filter(CampaignCustomer.campaign_customer_id == campaign_customer_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Campaign assignment not found.")

    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == assignment.campaign_id)
        .first()
    )
    if (
        current_user.role == "campaign_manager"
        and campaign.created_by != current_user.user_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Campaign manager is not authorized for this campaign.",
        )

    assignment.assignment_status = payload.assignment_status
    if "assigned_to_user_id" in payload.model_fields_set:
        _validate_staff_assignee(payload.assigned_to_user_id, db)
        assignment.assigned_to_user_id = payload.assigned_to_user_id

    try:
        db.commit()
        db.refresh(assignment)
        customer = (
            db.query(Customer)
            .filter(Customer.customer_pk == assignment.customer_pk)
            .first()
        )
        return _assigned_customer_response(assignment, customer)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Assignment status update violated a database constraint.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Campaign assignment update failed.")


@router.delete("/campaign-assignments/{campaign_customer_id}")
def delete_campaign_assignment(
    campaign_customer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    assignment = (
        db.query(CampaignCustomer)
        .filter(CampaignCustomer.campaign_customer_id == campaign_customer_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Campaign assignment not found.")

    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == assignment.campaign_id)
        .first()
    )
    if (
        current_user.role == "campaign_manager"
        and campaign.created_by != current_user.user_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Campaign manager is not authorized for this campaign.",
        )

    historical_prediction = (
        db.query(Prediction)
        .filter(
            Prediction.campaign_id == assignment.campaign_id,
            Prediction.customer_pk == assignment.customer_pk,
        )
        .first()
    )
    historical_contact = (
        db.query(ContactLog)
        .filter(
            ContactLog.campaign_id == assignment.campaign_id,
            ContactLog.customer_pk == assignment.customer_pk,
        )
        .first()
    )
    if historical_prediction or historical_contact:
        raise HTTPException(
            status_code=409,
            detail="Assignment cannot be deleted because historical prediction or contact records exist.",
        )

    db.delete(assignment)

    try:
        db.commit()
        return {
            "message": "Campaign assignment deleted successfully.",
            "campaign_customer_id": campaign_customer_id,
        }
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Campaign assignment cannot be deleted.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Campaign assignment deletion failed.")


@router.post("/campaigns", response_model=CampaignResponse, status_code=201)
def create_campaign(
    payload: CampaignCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    campaign = Campaign(
        campaign_name=payload.campaign_name,
        description=payload.description,
        start_date=payload.start_date,
        end_date=payload.end_date,
        status=payload.status,
        created_by=current_user.user_id,
    )
    db.add(campaign)

    try:
        db.commit()
        db.refresh(campaign)
        return _campaign_response(campaign)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Campaign creation violates a database constraint.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Campaign creation failed.")


@router.get("/campaigns", response_model=CampaignListResponse)
def list_campaigns(
    status: CampaignStatus | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = _visible_campaign_query(db, current_user)
    if status is not None:
        query = query.filter(Campaign.status == status)

    total = query.count()
    campaigns = (
        query.order_by(Campaign.campaign_id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [_campaign_response(campaign) for campaign in campaigns],
    }


@router.get("/campaigns/{campaign_id}", response_model=CampaignResponse)
def get_campaign(
    campaign_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campaign = (
        _visible_campaign_query(db, current_user)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return _campaign_response(campaign)


@router.put("/campaigns/{campaign_id}", response_model=CampaignResponse)
def update_campaign(
    campaign_id: int,
    payload: CampaignUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    campaign = (
        _visible_campaign_query(db, current_user)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")

    for field, value in payload.model_dump().items():
        setattr(campaign, field, value)

    try:
        db.commit()
        db.refresh(campaign)
        return _campaign_response(campaign)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Campaign update violates a database constraint.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Campaign update failed.")


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(
    campaign_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    campaign = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")

    related_exists = any(
        (
            db.query(CampaignCustomer)
            .filter(CampaignCustomer.campaign_id == campaign_id)
            .first(),
            db.query(Prediction)
            .filter(Prediction.campaign_id == campaign_id)
            .first(),
            db.query(ContactLog)
            .filter(ContactLog.campaign_id == campaign_id)
            .first(),
        )
    )
    if related_exists:
        raise HTTPException(
            status_code=409,
            detail=(
                "Campaign cannot be deleted because customer assignments, "
                "predictions, or contact logs exist."
            ),
        )

    db.delete(campaign)
    try:
        db.commit()
        return {"message": "Campaign deleted successfully.", "campaign_id": campaign_id}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Campaign cannot be deleted because related records exist.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Campaign deletion failed.")


def _customer_response(customer: Customer) -> CustomerResponse:
    """Convert the ORM-only default_status field to the public default field."""
    return CustomerResponse(
        customer_id=customer.customer_id,
        age=customer.age,
        job=customer.job,
        marital=customer.marital,
        education=customer.education,
        default=customer.default_status,
        balance=float(customer.balance),
        housing=customer.housing,
        loan=customer.loan,
        contact=customer.contact,
        day=customer.day,
        month=customer.month,
        campaign=customer.campaign,
        pdays=customer.pdays,
        previous=customer.previous,
        poutcome=customer.poutcome,
    )


def _customer_attributes(payload: CustomerCreate | CustomerUpdate) -> dict:
    """Map the API's default field to the ORM's default_status field."""
    values = payload.model_dump()
    values.pop("campaign_id", None)
    values["default_status"] = values.pop("default")
    return values


def _csv_error(row: int, field: str | None, message: str) -> dict:
    return {"row": row, "field": field, "message": message}


def _detect_csv_delimiter(text: str) -> str:
    sample = "\n".join(line for line in text.splitlines() if line.strip())[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;").delimiter
    except csv.Error:
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        return ";" if first_line.count(";") > first_line.count(",") else ","


def _parse_customer_csv(contents: bytes) -> tuple[list[tuple[int, CustomerCreate]], list[dict]]:
    """Parse and validate a customer CSV without touching the database."""
    try:
        text = contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [_csv_error(1, None, "CSV must be UTF-8 encoded.")]

    try:
        reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=_detect_csv_delimiter(text))
        raw_headers = reader.fieldnames or []
    except csv.Error as exc:
        return [], [_csv_error(1, None, f"CSV header could not be read: {exc}")]

    headers = [header.strip() if header is not None else "" for header in raw_headers]
    errors: list[dict] = []
    if not headers:
        return [], [_csv_error(1, None, "CSV must contain a header row.")]

    duplicate_headers = sorted({header for header in headers if headers.count(header) > 1})
    if duplicate_headers:
        errors.append(_csv_error(1, None, f"Duplicate column headers: {', '.join(duplicate_headers)}."))

    header_set = set(headers)
    is_uci = set(UCI_BANK_MARKETING_COLUMNS).issubset(header_set)
    if is_uci:
        required = set(UCI_BANK_MARKETING_COLUMNS)
        allowed = required | {"customer_id"}
    else:
        required = set(CUSTOMER_IMPORT_COLUMNS)
        allowed = required
    missing = sorted(required - header_set)
    unsupported = sorted(header_set - allowed)
    if missing:
        errors.append(_csv_error(1, None, f"Missing required columns: {', '.join(missing)}."))
    if unsupported:
        errors.append(_csv_error(1, None, f"Unsupported columns: {', '.join(unsupported)}."))
    if errors:
        return [], errors

    reader.fieldnames = headers
    parsed: list[tuple[int, CustomerCreate]] = []
    seen_ids: dict[str, int] = {}
    for row_number, row in enumerate(reader, start=2):
        if row.get(None):
            errors.append(_csv_error(row_number, None, "Row contains more values than the header columns."))
            continue
        row_error_start = len(errors)
        values = {column: (row.get(column) or "").strip() for column in headers}
        if not any(values.values()):
            errors.append(_csv_error(row_number, None, "Blank rows are not allowed."))
            continue
        if is_uci:
            if not values.get("customer_id"):
                values["customer_id"] = f"uci-{row_number - 1:06d}"
            duration = values.get("duration", "")
            target = values.get("y", "").lower()
            if not duration.isdigit():
                errors.append(_csv_error(row_number, "duration", "duration must be a non-negative integer."))
            if target not in {"yes", "no"}:
                errors.append(_csv_error(row_number, "y", "y must be either yes or no."))
            values = {column: values.get(column, "") for column in CUSTOMER_IMPORT_COLUMNS}
        else:
            values = {column: values.get(column, "") for column in CUSTOMER_IMPORT_COLUMNS}
        if len(errors) > row_error_start:
            continue
        try:
            customer = CustomerCreate(**values)
        except ValidationError as exc:
            for issue in exc.errors():
                field = str(issue.get("loc", [None])[-1])
                errors.append(_csv_error(row_number, field, str(issue.get("msg", "Invalid value."))))
            continue

        if customer.customer_id in seen_ids:
            errors.append(
                _csv_error(
                    row_number,
                    "customer_id",
                    f"Duplicate customer_id; first appears on row {seen_ids[customer.customer_id]}.",
                )
            )
            continue
        seen_ids[customer.customer_id] = row_number
        parsed.append((row_number, customer))

        if len(parsed) > MAX_CUSTOMER_IMPORT_ROWS:
            errors.append(_csv_error(row_number, None, f"CSV cannot contain more than {MAX_CUSTOMER_IMPORT_ROWS} data rows."))
            break

    return parsed, errors


def _raise_csv_import_error(message: str, errors: list[dict]) -> None:
    raise HTTPException(
        status_code=422,
        detail={
            "code": "csv_import_validation_error",
            "message": message,
            "details": errors,
            "imported_count": 0,
            "rejected_count": len({error.get("row") for error in errors}),
        },
    )


@router.post("/customers", response_model=CustomerResponse, status_code=201)
def create_customer(
    payload: CustomerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    existing = (
        db.query(Customer)
        .filter(Customer.customer_id == payload.customer_id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Customer ID already exists.")

    campaign = None
    if payload.campaign_id is not None:
        campaign = (
            db.query(Campaign)
            .filter(Campaign.campaign_id == payload.campaign_id)
            .first()
        )
        if campaign is None:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        if (
            current_user.role == "campaign_manager"
            and campaign.created_by != current_user.user_id
        ):
            raise HTTPException(
                status_code=403,
                detail="Campaign manager is not authorized for this campaign.",
            )
    elif current_user.role == "campaign_manager":
        raise HTTPException(
            status_code=422,
            detail="campaign_id is required for campaign manager customer creation.",
        )

    customer = Customer(**_customer_attributes(payload))
    db.add(customer)

    try:
        db.flush()
        if campaign is not None:
            db.add(
                CampaignCustomer(
                    campaign_id=campaign.campaign_id,
                    customer_pk=customer.customer_pk,
                    assigned_to_user_id=None,
                    assignment_status="assigned",
                )
            )
        db.commit()
        db.refresh(customer)
        return _customer_response(customer)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Customer ID already exists.")
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Customer creation failed.")


@router.post(
    "/customers/import",
    response_model=CustomerImportResponse,
    status_code=201,
)
async def import_customers(
    file: UploadFile = File(...),
    campaign_id: int | None = Form(default=None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "campaign_manager")),
):
    """Validate and atomically import customer rows from a UTF-8 CSV file."""
    filename = file.filename or ""
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=422, detail="Only .csv customer files are accepted.")

    if current_user.role == "campaign_manager" and campaign_id is None:
        raise HTTPException(
            status_code=422,
            detail="campaign_id is required for campaign manager customer import.",
        )

    campaign = None
    if campaign_id is not None:
        campaign = db.query(Campaign).filter(Campaign.campaign_id == campaign_id).first()
        if campaign is None:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        if current_user.role == "campaign_manager" and campaign.created_by != current_user.user_id:
            raise HTTPException(
                status_code=403,
                detail="Campaign manager is not authorized for this campaign.",
            )

    contents = await file.read()
    if len(contents) > MAX_CUSTOMER_IMPORT_BYTES:
        raise HTTPException(status_code=422, detail="CSV file exceeds the 10 MB size limit.")

    parsed, errors = _parse_customer_csv(contents)
    if errors:
        _raise_csv_import_error("CSV validation failed; no records were inserted.", errors)
    if not parsed:
        _raise_csv_import_error(
            "CSV validation failed; no records were inserted.",
            [_csv_error(2, None, "CSV must contain at least one data row.")],
        )

    customer_ids = [customer.customer_id for _, customer in parsed]
    existing_ids = {
        row[0]
        for row in db.query(Customer.customer_id)
        .filter(Customer.customer_id.in_(customer_ids))
        .all()
    }
    if existing_ids:
        duplicate_errors = [
            _csv_error(row_number, "customer_id", "Customer ID already exists in the database.")
            for row_number, customer in parsed
            if customer.customer_id in existing_ids
        ]
        _raise_csv_import_error("CSV validation failed; no records were inserted.", duplicate_errors)

    try:
        for _, payload in parsed:
            customer = Customer(**_customer_attributes(payload))
            db.add(customer)
            db.flush()
            if campaign is not None:
                db.add(
                    CampaignCustomer(
                        campaign_id=campaign.campaign_id,
                        customer_pk=customer.customer_pk,
                        assigned_to_user_id=None,
                        assignment_status="assigned",
                    )
                )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="CSV import violates a database constraint; no records were inserted.")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="CSV import failed; no records were inserted.")
    finally:
        await file.close()

    return {
        "imported_count": len(parsed),
        "assignment_count": len(parsed) if campaign is not None else 0,
        "rejected_count": 0,
        "errors": [],
    }


@router.get("/customers", response_model=CustomerListResponse)
def list_customers(
    customer_id: str | None = Query(default=None, min_length=1),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = _visible_customer_query(db, current_user)
    if customer_id:
        query = query.filter(Customer.customer_id == customer_id)

    total = query.count()
    records = (
        query.order_by(Customer.customer_pk)
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [_customer_response(customer) for customer in records],
    }


@router.get("/customers/{customer_id}", response_model=CustomerResponse)
def get_customer(
    customer_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = (
        _visible_customer_query(db, current_user)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return _customer_response(customer)


@router.get(
    "/customers/{customer_id}/explanation",
    response_model=ExplanationResponse,
)
def customer_explanation(
    customer_id: str,
    request: Request,
    campaign_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = _authorized_prediction_customer(customer_id, campaign_id, current_user, db)
    payload = _prediction_customer_input(customer, campaign_id)
    return explanation_service(request).explain(payload)


@router.put("/customers/{customer_id}", response_model=CustomerResponse)
def update_customer(
    customer_id: str,
    payload: CustomerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "campaign_manager")
    ),
):
    customer = (
        _visible_customer_query(db, current_user)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    if (
        current_user.role == "campaign_manager"
        and not _manager_customer_scope_is_safe(
            customer.customer_pk, current_user, db
        )
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Campaign manager cannot modify a customer associated with "
                "another manager's campaign."
            ),
        )

    for field, value in _customer_attributes(payload).items():
        setattr(customer, field, value)

    try:
        db.commit()
        db.refresh(customer)
        return _customer_response(customer)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Customer update violates a database constraint.")
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Customer update failed.")


@router.delete("/customers/{customer_id}")
def delete_customer(
    customer_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    customer = (
        db.query(Customer)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    related_exists = any(
        (
            db.query(CampaignCustomer)
            .filter(CampaignCustomer.customer_pk == customer.customer_pk)
            .first(),
            db.query(Prediction)
            .filter(Prediction.customer_pk == customer.customer_pk)
            .first(),
            db.query(ContactLog)
            .filter(ContactLog.customer_pk == customer.customer_pk)
            .first(),
        )
    )
    if related_exists:
        raise HTTPException(
            status_code=409,
            detail="Customer cannot be deleted because related campaign, prediction, or contact records exist.",
        )

    db.delete(customer)
    try:
        db.commit()
        return {"message": "Customer deleted successfully.", "customer_id": customer_id}
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Customer cannot be deleted because related records exist.",
        )
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Customer deletion failed.")


@router.get("/roc-curve")
def roc_curve(request: Request):
    _, data_service = services(request)
    return data_service.roc_curve()


@router.post("/predict", response_model=CustomerPredictionResponse)
def predict(
    payload: CustomerPredictionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    model_service, _ = services(request)

    try:
        customer = (
            db.query(Customer)
            .filter(Customer.customer_id == payload.customer_id)
            .first()
        )

        campaign = None
        assignment = None
        if payload.campaign_id is not None:
            campaign = (
                db.query(Campaign)
                .filter(Campaign.campaign_id == payload.campaign_id)
                .first()
            )
            if campaign is None:
                raise HTTPException(status_code=404, detail="Campaign not found.")

        if current_user.role == "admin":
            if campaign is not None:
                if customer is None:
                    raise HTTPException(status_code=404, detail="Customer not found.")
                assignment = (
                    db.query(CampaignCustomer)
                    .filter(
                        CampaignCustomer.campaign_id == campaign.campaign_id,
                        CampaignCustomer.customer_pk == customer.customer_pk,
                    )
                    .first()
                )
                if assignment is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Customer is not assigned to the supplied campaign.",
                    )

            customer_data = payload.model_dump(
                exclude={"customer_id", "campaign_id"}
            )
            customer_data["default_status"] = customer_data.pop("default")
            if customer is not None:
                for field, value in customer_data.items():
                    setattr(customer, field, value)
            else:
                customer = Customer(
                    customer_id=payload.customer_id,
                    **customer_data,
                )
                db.add(customer)
            db.flush()
        else:
            if payload.campaign_id is None:
                raise HTTPException(
                    status_code=422,
                    detail="campaign_id is required for this role.",
                )
            if customer is None:
                raise HTTPException(status_code=404, detail="Customer not found.")

            assignment = (
                db.query(CampaignCustomer)
                .filter(
                    CampaignCustomer.campaign_id == payload.campaign_id,
                    CampaignCustomer.customer_pk == customer.customer_pk,
                )
                .first()
            )
            if assignment is None:
                raise HTTPException(
                    status_code=409,
                    detail="Customer is not assigned to the supplied campaign.",
                )
            if current_user.role == "campaign_manager":
                if campaign.created_by != current_user.user_id:
                    raise HTTPException(
                        status_code=403,
                        detail="Campaign manager is not authorized for this campaign.",
                    )
            elif assignment.assigned_to_user_id != current_user.user_id:
                raise HTTPException(
                    status_code=403,
                    detail="Staff user is not assigned to this customer and campaign.",
                )
        # Authorization is checked against persisted records above, while
        # inference uses the validated values submitted for this request.
        model_input = payload

        result = model_service.predict(model_input)

        prediction = Prediction(
            customer_pk=customer.customer_pk,
            campaign_id=payload.campaign_id,
            predicted_response_class=result["predicted_response_class"],
            calibrated_response_probability=result["calibrated_response_probability"],
            raw_ranking_score=result["raw_ranking_score"],
            priority_category=result["priority_category"],
            priority_rank=None,
            model_name=model_service.model_name,
            calibration_method=model_service.calibration_method,
            predicted_by=current_user.user_id,
        )

        db.add(prediction)

        db.commit()
        return result

    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Prediction database constraint failed.")
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Prediction or database saving failed.",
        )


@router.post("/predict/explanation", response_model=ExplanationResponse)
def prediction_explanation(
    payload: CustomerPredictionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Explain the exact validated prediction payload without persisting a record."""
    _authorized_prediction_customer(
        payload.customer_id,
        payload.campaign_id,
        current_user,
        db,
    )
    return explanation_service(request).explain(payload)

def _validate_in_memory_batch_scope(
    customers: list,
    current_user: User,
    db: Session,
) -> None:
    """Validate campaign scope without requiring CSV customers in MySQL."""
    if current_user.role not in {"admin", "campaign_manager"}:
        raise HTTPException(
            status_code=403,
            detail="This prioritization workflow is restricted to administrators and campaign managers.",
        )
    campaign_ids = {customer.campaign_id for customer in customers}
    if None in campaign_ids:
        raise HTTPException(
            status_code=422,
            detail="campaign_id is required for every in-memory customer.",
        )

    for campaign_id in campaign_ids:
        campaign = (
            db.query(Campaign)
            .filter(Campaign.campaign_id == campaign_id)
            .first()
        )
        if campaign is None:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        if (
            current_user.role == "campaign_manager"
            and campaign.created_by != current_user.user_id
        ):
            raise HTTPException(
                status_code=403,
                detail="Campaign manager is not authorized for this campaign.",
            )


@router.post("/prioritize/in-memory", response_model=PrioritizationResponse)
def prioritize_in_memory(
    payload: PrioritizationRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "campaign_manager")),
):
    _validate_in_memory_batch_scope(payload.customers, current_user, db)
    model_service, _ = services(request)
    return {
        "ranking_method": "Descending raw ranking score from the underlying base Gradient Boosting pipeline",
        "probability_method": "Sigmoid-calibrated probability from calibrated_best_model.joblib",
        "customers": model_service.prioritize(payload.customers),
    }


@router.post("/prioritize", response_model=PrioritizationResponse)
def prioritize(
    payload: PrioritizationRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "campaign_manager")),
):
    _validate_batch_scope(payload.customers, current_user, db)
    model_service, _ = services(request)
    return {
        "ranking_method": "Descending raw ranking score from the underlying base Gradient Boosting pipeline",
        "probability_method": "Sigmoid-calibrated probability from calibrated_best_model.joblib",
        "customers": model_service.prioritize(payload.customers),
    }


@router.post("/capacity-analysis", response_model=CapacityAnalysisResponse)
def capacity_analysis(
    payload: CapacityAnalysisRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "campaign_manager")),
):
    _validate_batch_scope(payload.customers, current_user, db)
    model_service, _ = services(request)
    return model_service.capacity_analysis(payload.customers, payload.capacity_percentage)


@router.post("/capacity-analysis/in-memory", response_model=CapacityAnalysisResponse)
def capacity_analysis_in_memory(
    payload: CapacityAnalysisRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "campaign_manager")),
):
    """Analyze an uploaded batch without requiring customers in MySQL."""
    _validate_in_memory_batch_scope(payload.customers, current_user, db)
    model_service, _ = services(request)
    return model_service.capacity_analysis(payload.customers, payload.capacity_percentage)

@router.get(
    "/predictions",
    response_model=PredictionHistoryResponse,
)
def prediction_history(
    customer_id: str | None = Query(default=None, min_length=1),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = (
        db.query(Prediction, Customer.customer_id)
        .join(
            Customer,
            Prediction.customer_pk == Customer.customer_pk,
        )
    )

    query = _apply_prediction_scope(query, current_user)

    if customer_id:
        query = query.filter(
            Customer.customer_id == customer_id
        )

    total = query.count()

    records = (
        query
        .order_by(
            Prediction.predicted_at.desc(),
            Prediction.prediction_id.desc(),
        )
        .offset(skip)
        .limit(limit)
        .all()
    )

    items = []

    for prediction, customer in records:
        items.append(
            PredictionHistoryItem(
                prediction_id=prediction.prediction_id,
                customer_id=customer,
                predicted_response_class=prediction.predicted_response_class,
                calibrated_response_probability=float(
                    prediction.calibrated_response_probability
                ),
                raw_ranking_score=float(
                    prediction.raw_ranking_score
                ),
                priority_category=prediction.priority_category,
                model_name=prediction.model_name,
                calibration_method=prediction.calibration_method,
            )
        )

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": items,
    }
