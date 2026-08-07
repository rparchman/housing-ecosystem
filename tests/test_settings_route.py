"""
Per-county settings (api/routes/settings.py).

Written after a live check showed GET and PUT returning different shapes -
PUT omitted `configured`, so a client re-rendering from the write response
would show a county as unconfigured immediately after configuring it. No
test existed to catch that, which is the same gap that let login stay broken
under a green suite.
"""
import pytest
from fastapi import HTTPException

from api.routes import settings as settings_route
from conftest import ADMIN_USER


def admin():
    return dict(ADMIN_USER)


# --- reads -----------------------------------------------------------

def test_get_settings_returns_defaults_when_no_row_exists(patch_get_cursor):
    patch_get_cursor.results = [None]
    result = settings_route.get_settings("Wayne", current_user=admin())

    # Not a 404: an unconfigured county still has effective policy.
    assert result["configured"] is False
    assert result["offer_deadline_days"] == 21
    assert result["require_score_before_approval"] is False
    assert "side_lot" in result["enabled_programs"]


def test_get_settings_returns_stored_values(patch_get_cursor):
    patch_get_cursor.results = [
        {"county": "Wayne", "offer_deadline_days": 14, "require_score_before_approval": True},
    ]
    result = settings_route.get_settings("Wayne", current_user=admin())

    assert result["configured"] is True
    assert result["offer_deadline_days"] == 14
    assert result["require_score_before_approval"] is True
    # Unset columns still fall back to defaults rather than vanishing.
    assert result["offer_deadline_reminder_days"] == 3


def test_get_settings_is_case_insensitive_on_county(patch_get_cursor):
    patch_get_cursor.results = [None]
    settings_route.get_settings("wayne", current_user=admin())

    sql, params = patch_get_cursor.calls[0]
    # 'wayne', 'Wayne' and 'WAYNE' must be one county, not three rows.
    assert "lower(county) = lower(%(county)s)" in sql
    assert params["county"] == "wayne"


def test_director_without_a_grant_cannot_read_another_county(patch_get_cursor, director_user):
    patch_get_cursor.results = [None]  # no user_county_access row
    with pytest.raises(HTTPException) as exc_info:
        settings_route.get_settings("Genesee", current_user=director_user)

    assert exc_info.value.status_code == 403


# --- writes ----------------------------------------------------------

def test_update_returns_the_same_shape_as_get(patch_get_cursor):
    patch_get_cursor.results = [
        None,  # load() for the audit 'before'
        {"county": "Wayne", "offer_deadline_days": 14, "require_score_before_approval": True},
    ]
    body = settings_route.SettingsUpdate(offer_deadline_days=14, require_score_before_approval=True)
    result = settings_route.update_settings("Wayne", body, current_user=admin())

    # The regression this file was written for.
    assert result["configured"] is True
    assert result["offer_deadline_days"] == 14


def test_update_only_writes_fields_that_were_supplied(patch_get_cursor):
    """
    exclude_unset matters: without it, every PUT would blast unmentioned
    columns back to their model defaults, so changing a contact phone would
    silently reset a county's approval policy.
    """
    patch_get_cursor.results = [None, {"county": "Wayne", "offer_deadline_days": 14}]
    body = settings_route.SettingsUpdate(offer_deadline_days=14)
    settings_route.update_settings("Wayne", body, current_user=admin())

    sql, params = [c for c in patch_get_cursor.calls if "INSERT INTO county_settings" in c[0]][0]
    assert "offer_deadline_days" in params
    assert "require_score_before_approval" not in params
    assert "contact_email" not in params


def test_update_rejects_an_empty_program_list(patch_get_cursor):
    """Would leave applicants with nothing to apply for while the portal
    still looked like it was working."""
    body = settings_route.SettingsUpdate(enabled_programs=[])
    with pytest.raises(HTTPException) as exc_info:
        settings_route.update_settings("Wayne", body, current_user=admin())

    assert exc_info.value.status_code == 400
    assert patch_get_cursor.calls == []  # rejected before touching the DB


def test_update_rejects_an_unknown_program(patch_get_cursor):
    body = settings_route.SettingsUpdate(enabled_programs=["side_lot", "not_a_program"])
    with pytest.raises(HTTPException) as exc_info:
        settings_route.update_settings("Wayne", body, current_user=admin())

    assert exc_info.value.status_code == 400
    assert "not_a_program" in exc_info.value.detail


def test_update_rejects_an_empty_body(patch_get_cursor):
    with pytest.raises(HTTPException) as exc_info:
        settings_route.update_settings("Wayne", settings_route.SettingsUpdate(), current_user=admin())

    assert exc_info.value.status_code == 400


def test_deadline_days_is_bounded():
    """Bounds live in the model and in the DB CHECK constraint, so a bad
    value cannot arrive through either door."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        settings_route.SettingsUpdate(offer_deadline_days=0)
    with pytest.raises(ValidationError):
        settings_route.SettingsUpdate(offer_deadline_days=400)


def test_director_without_a_grant_cannot_write(patch_get_cursor, director_user):
    patch_get_cursor.results = [None]
    body = settings_route.SettingsUpdate(offer_deadline_days=14)
    with pytest.raises(HTTPException) as exc_info:
        settings_route.update_settings("Genesee", body, current_user=director_user)

    assert exc_info.value.status_code == 403
    assert [c for c in patch_get_cursor.calls if "INSERT" in c[0]] == []
