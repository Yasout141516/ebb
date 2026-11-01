"""Every request but /health acts as the user its login token names; Costs is for admins."""

from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.routing import APIRoute

from ebb.api.app import create_app
from ebb.api.services import current_admin, current_user, user_from_header_or_body
from ebb.llm.quota import CappedTutor, UserQuotaExceeded
from ebb.llm.request import request_scope
from tests.api_support import USER, client, make_services, token_for
from tests.fakes import FakeTutor, MemoryStore

SIGN_IN = {"error": "Sign in to continue."}
COSTS = ("/costs/summary", "/costs/calls", "/costs/prices")


def test_routes_need_a_token():
    services = make_services()

    missing = client(services, token=None).get("/subjects")
    junk = client(services, token="junk").get("/subjects")
    other_scheme = client(services, token=None).get(
        "/subjects", headers={"Authorization": "Basic dXNlcjpwYXNz"}
    )

    for response in (missing, junk, other_scheme):
        assert response.status_code == 401
        assert response.json() == SIGN_IN


def test_health_needs_no_token():
    response = client(make_services(), token=None).get("/health")

    assert response.status_code == 200
    assert "costs" not in response.json()


def test_first_request_creates_the_profile():
    services = make_services()
    newcomer = uuid4()

    response = client(services, user_id=newcomer).get("/subjects")

    assert response.status_code == 200
    assert response.json() == []
    assert newcomer in services.store.profiles
    assert services.store.timezones[newcomer] == "UTC"


def test_me_says_who_sees_costs():
    services = make_services()

    admin = client(services, email="admin@example.com").get("/me")
    learner = client(services).get("/me")
    unverified = client(services, token=token_for(USER, "admin@example.com", verified=False)).get(
        "/me"
    )

    assert admin.json() == {"email": "admin@example.com", "costs": True}
    assert learner.json() == {"email": "learner@example.com", "costs": False}
    assert unverified.json() == {"email": "admin@example.com", "costs": False}
    assert client(services, token=None).get("/me").status_code == 401


def test_me_hides_costs_from_the_admin_when_the_page_is_off():
    services = make_services()
    services.settings.ebb_show_costs = False

    me = client(services, email="admin@example.com").get("/me").json()

    assert me == {"email": "admin@example.com", "costs": False}


def test_costs_are_404_for_non_admins():
    services = make_services()
    learner = client(services)
    admin = client(services, email="admin@example.com")

    for path in COSTS:
        refused = learner.get(path)
        assert refused.status_code == 404
        assert refused.json() == {"error": "Not found."}
        assert admin.get(path).status_code == 200
        assert client(services, token=None).get(path).status_code == 401


def test_auth_not_configured_is_503():
    text = "Sign-in isn't set up: SUPABASE_URL is not set."
    services = make_services(auth=None, auth_error=text)

    response = client(services).get("/subjects")

    assert response.status_code == 503
    assert response.json() == {"error": text}


def test_daily_cap_is_per_user():
    store, inner = MemoryStore(), FakeTutor()
    now = datetime(2026, 10, 23, 12, 0, tzinfo=UTC)
    tutor = CappedTutor(inner, store, 1, ZoneInfo("UTC"), lambda: now)
    a, b = uuid4(), uuid4()

    with request_scope(a):
        tutor.extend_concepts("Networks", [])
        with pytest.raises(UserQuotaExceeded):
            tutor.extend_concepts("Networks", [])
    with request_scope(b):
        tutor.extend_concepts("Networks", [])

    assert store.ai_calls == {(a, now.date()): 1, (b, now.date()): 1}
    assert len(inner.extend_calls) == 2


def test_the_daily_cap_needs_a_request():
    tutor = CappedTutor(FakeTutor(), MemoryStore(), 5, ZoneInfo("UTC"), lambda: datetime.now(UTC))

    with pytest.raises(RuntimeError):
        tutor.extend_concepts("Networks", [])


def _needs(dependant, call) -> bool:
    return dependant.call is call or any(_needs(d, call) for d in dependant.dependencies)


def _api_routes(routes) -> list[APIRoute]:
    """Every APIRoute, those of included routers too (FastAPI wraps each included router)."""
    found = []
    for r in routes:
        if isinstance(r, APIRoute):
            found.append(r)
        elif (router := getattr(r, "original_router", None)) is not None:
            found.extend(_api_routes(router.routes))
    return found


def test_every_route_but_health_acts_as_the_signed_in_user():
    routes = _api_routes(create_app(make_services()).routes)

    open_routes = [
        r.path
        for r in routes
        if not _needs(r.dependant, current_user)
        and not _needs(r.dependant, user_from_header_or_body)  # a closing tab's release
    ]
    admin_routes = sorted(r.path for r in routes if _needs(r.dependant, current_admin))

    assert len(routes) > 20
    assert open_routes == ["/health"]
    assert admin_routes == ["/costs/calls", "/costs/prices", "/costs/summary"]
