"""Test suite for the admin customisations."""

from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse


@pytest.fixture
def staff_client(django_user_model) -> Client:
    """Client logged in as a staff user who can view, but is not a superuser."""
    user = django_user_model.objects.create_user(
        username="staffuser", password="1234", is_staff=True
    )
    user.user_permissions.add(Permission.objects.get(codename="view_timeentry"))
    client = Client()
    client.force_login(user)
    return client


@pytest.mark.django_db
@patch("main.admin.sync_timesheets", return_value=[])
class TestSyncTimesheetsView:
    """Tests for the admin view that forces a timesheet synchronisation."""

    @property
    def _url(self):
        return reverse("admin:sync-timesheets")

    def test_anonymous_redirected_to_login(self, mock_sync, client):
        """Anonymous users are sent to the admin login and nothing is synced."""
        response = client.post(self._url)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url.startswith(reverse("admin:login"))
        mock_sync.assert_not_called()

    def test_non_staff_redirected_to_login(self, mock_sync, auth_client):
        """Users without staff status are sent to the admin login."""
        response = auth_client.post(self._url)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url.startswith(reverse("admin:login"))
        mock_sync.assert_not_called()

    def test_staff_non_superuser_forbidden(self, mock_sync, staff_client):
        """Staff users who are not superusers cannot trigger the sync."""
        response = staff_client.post(self._url)
        assert response.status_code == HTTPStatus.FORBIDDEN
        mock_sync.assert_not_called()

    def test_get_not_allowed(self, mock_sync, admin_client):
        """The sync cannot be triggered with a GET request."""
        response = admin_client.get(self._url)
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
        mock_sync.assert_not_called()

    def test_post_without_csrf_token_rejected(self, mock_sync, admin_user):
        """The sync is CSRF protected."""
        client = Client(enforce_csrf_checks=True)
        client.force_login(admin_user)
        response = client.post(self._url)
        assert response.status_code == HTTPStatus.FORBIDDEN
        mock_sync.assert_not_called()

    def test_superuser_success(self, mock_sync, admin_client):
        """Superusers can sync, and are told it went well."""
        response = admin_client.post(self._url)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse("admin:main_timeentry_changelist")
        mock_sync.assert_called_once()
        msgs = [str(m) for m in get_messages(response.wsgi_request)]
        assert msgs == ["Synchronisation completed successfully!"]

    def test_superuser_with_issues(self, mock_sync, admin_client):
        """Issues found during the sync are reported as an error message."""
        mock_sync.return_value = ["Issue 1", "Issue 2"]
        response = admin_client.post(self._url)
        assert response.status_code == HTTPStatus.FOUND
        msgs = list(get_messages(response.wsgi_request))
        assert [str(m) for m in msgs] == ["Issue 1\nIssue 2"]
        assert msgs[0].level_tag == "error"


@pytest.mark.django_db
class TestTimeEntryChangelist:
    """Tests for the sync button in the TimeEntry admin changelist."""

    @property
    def _url(self):
        return reverse("admin:main_timeentry_changelist")

    _button = "Synchronise Timesheets"

    def test_button_shown_to_superuser(self, admin_client):
        """Superusers see the sync button, as a POST form."""
        response = admin_client.get(self._url)
        assert response.status_code == HTTPStatus.OK
        assert response.context["can_sync_timesheets"] is True
        content = response.content.decode()
        assert self._button in content
        assert (
            f'<form method="post" action="{reverse("admin:sync-timesheets")}">'
            in content
        )

    def test_button_hidden_from_staff_non_superuser(self, staff_client):
        """Staff users who are not superusers do not see the sync button."""
        response = staff_client.get(self._url)
        assert response.status_code == HTTPStatus.OK
        assert response.context["can_sync_timesheets"] is False
        assert self._button not in response.content.decode()
