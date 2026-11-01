"""Services and a client for API tests: memory store, fake tutor, fixed clock, and login
tokens signed with a test secret."""

import time
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import jwt
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from ebb.api.app import create_app
from ebb.api.auth import TokenVerifier
from ebb.api.drafts import Drafts
from ebb.api.services import Services
from ebb.config import Settings
from ebb.graph.build import build_graph
from ebb.learn.graph import build_learn_graph
from ebb.learn.service import LearnSessions
from ebb.study import StudySessions
from tests.fakes import FakeTutor, MemoryStore

USER = UUID("00000000-0000-0000-0000-000000000001")
NOW = datetime(2026, 10, 23, 12, 0, tzinfo=UTC)
TEST_SECRET = "api-test-secret-api-test-secret-api-test"
ISSUER = "http://localhost:54321/auth/v1"
_THEIRS = "<a token for the client's user>"  # client()'s default: sign in as `user_id`


def token_for(user_id: UUID, email: str = "learner@example.com", provider: str = "google") -> str:
    """A login token for `user_id`, as Supabase Auth would sign it after a sign-in with
    `provider` (valid for an hour)."""
    claims = {
        "sub": str(user_id),
        "aud": "authenticated",
        "iss": ISSUER,
        "exp": int(time.time()) + 3600,
        "email": email,
        "app_metadata": {"provider": provider, "providers": [provider]},
    }
    return jwt.encode(claims, TEST_SECRET, algorithm="HS256")


def make_services(**overrides: Any) -> Services:
    settings = Settings(_env_file=None, ebb_timezone="UTC", tavily_api_key=None)
    store, tutor, saver = MemoryStore(), FakeTutor(), InMemorySaver()
    graph = build_graph(tutor, store, saver, now=lambda: NOW)
    services = Services(
        settings=settings,
        store=store,
        tutor=tutor,
        config_error=None,
        web=None,
        sessions=StudySessions(store, graph, saver, lambda: NOW),
        learn=LearnSessions(store, build_learn_graph(tutor, store, saver, now=lambda: NOW), saver),
        # Reads `services` when called, so it sees the tutor the overrides put in.
        drafts=Drafts(lambda: services.require_tutor(), lambda: NOW),
        auth=TokenVerifier(
            ISSUER, secret=TEST_SECRET, admin_emails=frozenset({"admin@example.com"})
        ),
        auth_error=None,
        tz=ZoneInfo("UTC"),
        now=lambda: NOW,
    )
    services = replace(services, **overrides)
    return services


def client(
    services: Services,
    user_id: UUID = USER,
    email: str = "learner@example.com",
    token: str | None = _THEIRS,
) -> TestClient:
    """A client signed in as `user_id`; `token` sends that token instead (None: no token)."""
    if token is _THEIRS:
        token = token_for(user_id, email)
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    return TestClient(create_app(services), headers=headers)
