"""Offline tests for campaign-level contact visibility."""

from types import SimpleNamespace

from backend.routes import _contact_campaign_visible


class FakeQuery:
    def __init__(self, result):
        self.result = result

    def filter(self, *criteria):
        return self

    def first(self):
        return self.result


class FakeSession:
    def __init__(self, *results):
        self.results = list(results)

    def query(self, *models):
        return FakeQuery(self.results.pop(0))


def user(user_id, role):
    return SimpleNamespace(user_id=user_id, role=role)


def campaign(created_by):
    return SimpleNamespace(created_by=created_by)


def assignment():
    return SimpleNamespace()


def test_admin_can_view_existing_campaign():
    assert _contact_campaign_visible(10, user(1, "admin"), FakeSession(campaign(99))) is True


def test_admin_cannot_view_missing_campaign():
    assert _contact_campaign_visible(10, user(1, "admin"), FakeSession(None)) is False


def test_manager_can_view_owned_campaign():
    assert _contact_campaign_visible(10, user(7, "campaign_manager"), FakeSession(campaign(7))) is True


def test_manager_cannot_view_another_managers_campaign():
    assert _contact_campaign_visible(10, user(7, "campaign_manager"), FakeSession(campaign(8))) is False


def test_staff_can_view_campaign_with_matching_assignment():
    assert _contact_campaign_visible(10, user(12, "staff"), FakeSession(campaign(7), assignment())) is True


def test_staff_cannot_view_campaign_without_assignment():
    assert _contact_campaign_visible(10, user(12, "staff"), FakeSession(campaign(7), None)) is False


def test_missing_campaign_is_false_for_non_admin_roles():
    for role in ("campaign_manager", "staff"):
        assert _contact_campaign_visible(10, user(7, role), FakeSession(None)) is False


def test_unknown_role_is_denied_for_existing_campaign():
    assert _contact_campaign_visible(10, user(99, "unknown"), FakeSession(campaign(99))) is False
