"""Offline tests for campaign status validation."""

import pytest
from pydantic import ValidationError

from backend.schemas import CampaignCreate


@pytest.mark.parametrize("status", ["planned", "active", "completed", "cancelled"])
def test_supported_campaign_statuses_are_accepted(status):
    campaign = CampaignCreate(
        campaign_name="Schema test campaign",
        start_date="2026-01-01",
        status=status,
    )
    assert campaign.status == status


@pytest.mark.parametrize("status", ["paused", "unknown"])
def test_unsupported_campaign_statuses_are_rejected(status):
    with pytest.raises(ValidationError):
        CampaignCreate(
            campaign_name="Schema test campaign",
            start_date="2026-01-01",
            status=status,
        )
