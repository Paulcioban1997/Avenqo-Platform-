"""Tenant reports-to hierarchy stays inside the company and rejects cycles."""

from backend.app.core.permission_grants import grants_for_responsibility
from backend.app.models.base import UserRole
from tests.backend.test_auth import auth_environment
from tests.backend.test_security_center import account, headers
from tests.backend.test_auth import NON_SENSITIVE_TEST_PASSWORD


def test_manager_assignment_is_tenant_scoped_and_rejects_cycles(auth_environment):
    client, _factory, notifier = auth_environment
    owner = account(client, notifier, "hier-owner@example.com", "Hier Co")
    owner_headers = headers(owner)
    first = client.post(
        "/api/v1/employees",
        headers=owner_headers,
        json={
            "first_name": "Ada",
            "last_name": "Martin",
            "email": "ada.hier@example.com",
            "password": NON_SENSITIVE_TEST_PASSWORD,
            "role": "manager",
            "job_title": "Team supervisor",
        },
    )
    second = client.post(
        "/api/v1/employees",
        headers=owner_headers,
        json={
            "first_name": "Leo",
            "last_name": "Roy",
            "email": "leo.hier@example.com",
            "password": NON_SENSITIVE_TEST_PASSWORD,
            "role": "user",
            "job_title": "Warehouse clerk",
        },
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    manager_id = first.json()["id"]
    employee_id = second.json()["id"]

    assigned = client.patch(
        f"/api/v1/employees/{employee_id}",
        headers=owner_headers,
        json={"reports_to_user_id": manager_id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["reports_to_user_id"] == manager_id

    cycle = client.patch(
        f"/api/v1/employees/{manager_id}",
        headers=owner_headers,
        json={"reports_to_user_id": employee_id},
    )
    assert cycle.status_code == 403

    team = client.get("/api/v1/workspace/team", headers=owner_headers)
    assert team.status_code == 200
    card = next(item for item in team.json() if item["id"] == employee_id)
    assert card["reports_to_user_id"] == manager_id

    other = account(client, notifier, "hier-other@example.com", "Other Hier")
    foreign = client.patch(
        f"/api/v1/employees/{employee_id}",
        headers=headers(other),
        json={"reports_to_user_id": other["user"]["id"]},
    )
    assert foreign.status_code in {403, 404}


def test_occupation_grants_adapt_permissions_without_changing_stored_titles():
    books = set(grants_for_responsibility("Bookkeeper", UserRole.ANALYST))
    desk = set(grants_for_responsibility("Receptionist", UserRole.USER))
    sales = set(grants_for_responsibility("Sales advisor", UserRole.USER))
    assert books != desk
    assert "accounting:read" in books or any(item.startswith("accounting:") for item in books)
    assert desk != sales
