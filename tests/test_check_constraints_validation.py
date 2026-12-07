"""Tests for application-level CHECK constraint validation in Pydantic schemas."""

from datetime import date

import pytest
from pydantic import ValidationError

from backend.schemas import (
    AssignmentCreate,
    AssignmentStatusUpdate,
    CampaignCreate,
    ContactCreate,
    CustomerCreate,
)


@pytest.mark.parametrize(
    "status_value",
    ["assigned", "contacted", "completed", "removed"],
)
def test_assignment_status_accepts_all_permitted_values(status_value: str) -> None:
    created = AssignmentCreate(
        campaign_id=1,
        customer_id="CUST-001",
        assignment_status=status_value,
    )
    updated = AssignmentStatusUpdate(assignment_status=status_value)

    assert created.assignment_status == status_value
    assert updated.assignment_status == status_value
    assert len(created.assignment_status) <= 20


@pytest.mark.parametrize(
    "bad_status",
    ["pending", "in_progress", "", "   ", "a" * 21, "ASSIGNED"],
)
def test_assignment_status_rejects_invalid_values(bad_status: str) -> None:
    with pytest.raises(ValidationError):
        AssignmentCreate(
            campaign_id=1,
            customer_id="CUST-001",
            assignment_status=bad_status,
        )

    with pytest.raises(ValidationError):
        AssignmentStatusUpdate(assignment_status=bad_status)


@pytest.mark.parametrize("channel", ["phone", "email", "sms", "other"])
def test_contact_channel_accepts_all_permitted_values(channel: str) -> None:
    payload = ContactCreate(
        customer_id="CUST-001",
        campaign_id=1,
        contact_channel=channel,
        contact_outcome="connected",
    )
    assert payload.contact_channel == channel
    assert len(payload.contact_channel) <= 20


@pytest.mark.parametrize(
    "bad_channel",
    ["whatsapp", "fax", "", "   ", "c" * 21, "PHONE"],
)
def test_contact_channel_rejects_invalid_values(bad_channel: str) -> None:
    with pytest.raises(ValidationError):
        ContactCreate(
            customer_id="CUST-001",
            campaign_id=1,
            contact_channel=bad_channel,
            contact_outcome="connected",
        )


@pytest.mark.parametrize(
    "outcome",
    [
        "connected",
        "not_connected",
        "interested",
        "not_interested",
        "callback_requested",
        "subscribed",
        "other",
    ],
)
def test_contact_outcome_accepts_all_permitted_values(outcome: str) -> None:
    payload = ContactCreate(
        customer_id="CUST-001",
        campaign_id=1,
        contact_channel="phone",
        contact_outcome=outcome,
    )
    assert payload.contact_outcome == outcome
    assert len(payload.contact_outcome) <= 30


@pytest.mark.parametrize(
    "bad_outcome",
    ["converted", "voicemail", "", "   ", "o" * 31, "CONNECTED"],
)
def test_contact_outcome_rejects_invalid_values(bad_outcome: str) -> None:
    with pytest.raises(ValidationError):
        ContactCreate(
            customer_id="CUST-001",
            campaign_id=1,
            contact_channel="phone",
            contact_outcome=bad_outcome,
        )


def test_existing_customer_and_campaign_validation_unchanged() -> None:
    customer = CustomerCreate(
        customer_id="CUST-100",
        age=35,
        job="management",
        marital="married",
        education="tertiary",
        default="no",
        balance=1250.0,
        housing="yes",
        loan="no",
        contact="cellular",
        day=15,
        month="may",
        campaign=1,
        pdays=-1,
        previous=0,
        poutcome="unknown",
    )
    assert customer.age == 35

    with pytest.raises(ValidationError):
        CustomerCreate(
            customer_id="CUST-101",
            age=17,
            job="management",
            marital="married",
            education="tertiary",
            default="no",
            balance=1250.0,
            housing="yes",
            loan="no",
            contact="cellular",
            day=15,
            month="may",
            campaign=1,
            pdays=-1,
            previous=0,
            poutcome="unknown",
        )

    campaign = CampaignCreate(
        campaign_name="Q4 Retention",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        status="planned",
    )
    assert campaign.status == "planned"

    with pytest.raises(ValidationError):
        CampaignCreate(
            campaign_name="Bad Range",
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 1),
            status="planned",
        )
