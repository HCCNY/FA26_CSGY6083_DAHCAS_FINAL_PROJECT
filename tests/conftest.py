"""Shared test fixtures."""

import pytest

from app.dependencies.auth import require_admin
from app.repositories.user_repository import ROLE_ADMIN, AuthenticatedUser
from main import app


@pytest.fixture
def act_as_admin():
    """Make require_admin pass, for tests of the admin-only create/delete routes.

    The routes' own access rules are tested in test_authorization.py.
    """
    admin = AuthenticatedUser(user_id=1, username="admin", role=ROLE_ADMIN, customer_id=None)
    app.dependency_overrides[require_admin] = lambda: admin
    yield
    app.dependency_overrides.pop(require_admin, None)
