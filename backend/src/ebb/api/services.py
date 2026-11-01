"""What the routes share, built once at startup (or by a test)."""

import atexit
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends, Request
from starlette.concurrency import run_in_threadpool

from ebb.api.auth import NotSignedIn, TokenVerifier, User, verifier_from_settings
from ebb.api.drafts import Drafts
from ebb.clock import utc_now
from ebb.config import ConfigError, Settings, resolve_timezone
from ebb.db.migrate import migrate
from ebb.db.pool import make_pool
from ebb.db.repo import PgStore
from ebb.domain import Subject
from ebb.learn.service import LearnSessions
from ebb.llm.tutor import Tutor
from ebb.store import Store
from ebb.study import StudySessions
from ebb.web import WebSearch

MAX_TOKEN_BYTES = 16 * 1024  # a login token is a few kilobytes at most


@dataclass
class Services:
    """One instance serves every request. `sessions` is shared by many drivers, so
    the API never calls its `hold`. `tutor` is None when it could not be configured;
    `config_error` then says why. `timezone_error` says why EBB_TIMEZONE was not used
    (`tz` is then UTC). `auth` checks login tokens; it is None when sign-in isn't set up,
    and `auth_error` then says why. `seen` holds the users whose profile this process has
    already made sure of."""

    settings: Settings
    store: Store
    tutor: Tutor | None
    config_error: str | None
    web: WebSearch | None
    sessions: StudySessions
    learn: LearnSessions
    drafts: Drafts
    auth: TokenVerifier | None
    auth_error: str | None
    tz: ZoneInfo
    now: Callable[[], datetime]
    timezone_error: str | None = None
    seen: set[UUID] = field(default_factory=set)

    def require_tutor(self) -> Tutor:
        """The tutor; raises ConfigError, saying why, when it isn't configured."""
        if self.tutor is None:
            raise ConfigError(self.config_error or "The tutor is not configured.")
        return self.tutor


def services_of(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


def current_user(request: Request) -> User:
    """The user the request's login token names. Raises NotSignedIn (a 401) without a
    valid `Authorization: Bearer` token, and ConfigError (a 503) when sign-in isn't set up.
    A user's first request in this process makes sure they have a profile.

    A plain function, so FastAPI runs it on a worker thread: checking an ES256 token may
    fetch Supabase's signing keys."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return _signed_in(services_of(request), token if scheme.lower() == "bearer" else "")


async def user_from_header_or_body(request: Request) -> User:
    """As `current_user`, but without an Authorization header the token may be the whole
    request body, as text/plain: a closing tab can send that without a CORS preflight, which
    it couldn't wait for. The body is read only when there is no header."""
    if "Authorization" in request.headers:
        return await run_in_threadpool(current_user, request)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_TOKEN_BYTES:
            raise NotSignedIn("login token too long")
    token = body.decode(errors="replace")
    return await run_in_threadpool(_signed_in, services_of(request), token)


def _signed_in(services: Services, token: str) -> User:
    """The user `token` names, their profile made sure of on first sight."""
    if services.auth is None:
        raise ConfigError(services.auth_error or "Sign-in isn't set up.")
    if not token.strip():
        raise NotSignedIn("no login token")
    user = services.auth.user(token.strip())
    if user.id not in services.seen:
        services.store.ensure_profile(user.id)
        services.store.set_timezone(user.id, services.tz.key)
        services.seen.add(user.id)
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def current_admin(user: CurrentUser) -> User:
    """The signed-in user when they are an admin; anyone else gets a 404 (LookupError), as
    if the page weren't there."""
    if not user.admin:
        raise LookupError("admins only")
    return user


def owned_subject(services: Services, user_id: UUID, subject_id: UUID) -> Subject:
    """The user's subject; raises LookupError (a 404) for anyone else's or none."""
    subject = services.store.get_subject(user_id, subject_id)
    if subject is None:
        raise LookupError(f"subject {subject_id} not found")
    return subject


class NoTutor:
    """Stands in for the tutor when it is not configured: every call says why."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def __getattr__(self, name: str) -> Callable[..., Any]:
        def refuse(*args: Any, **kwargs: Any) -> Any:
            raise ConfigError(self.reason)

        return refuse


def build_services(settings: Settings) -> Services:
    from ebb.db.saver import postgres_saver
    from ebb.graph.build import build_graph
    from ebb.learn.graph import build_learn_graph
    from ebb.llm.gateway import StoreRecorder
    from ebb.llm.quota import CappedTutor
    from ebb.llm.tutor import LangChainTutor
    from ebb.web import web_search

    pool = make_pool(settings.database_url)
    atexit.register(pool.close)
    with pool.connection() as conn:
        migrate(conn)
    store = PgStore(pool)
    timezone_error: str | None = None
    try:
        tz = resolve_timezone(settings.ebb_timezone)
    except ConfigError as error:  # shown on /health; the API still starts
        tz, timezone_error = ZoneInfo("UTC"), str(error)
    auth: TokenVerifier | None
    auth_error: str | None = None
    try:
        auth = verifier_from_settings(settings)
    except ConfigError as error:  # every route but /health says why; the API still starts
        auth, auth_error = None, str(error)

    tutor: Tutor | None
    config_error: str | None = None
    try:
        # Every call runs in a request scope (CappedTutor refuses any other), and the scope
        # names the user it is recorded under: the recorder's own user is never used.
        recorder = StoreRecorder(store, settings.ebb_dev_user_id)
        tutor = CappedTutor(
            LangChainTutor.from_settings(settings, recorder=recorder),
            store,
            settings.ebb_daily_ai_calls,
            tz,
            utc_now,
        )
    except ConfigError as error:
        tutor, config_error = None, str(error)
    web = web_search(settings)
    saver = postgres_saver(store)
    graph = build_graph(tutor or NoTutor(config_error or ""), store, saver, web=web)
    sessions = StudySessions(store, graph, saver, utc_now)
    learn_graph = build_learn_graph(tutor or NoTutor(config_error or ""), store, saver, web=web)
    learn = LearnSessions(store, learn_graph, saver)
    services = Services(
        settings=settings,
        store=store,
        tutor=tutor,
        config_error=config_error,
        web=web,
        sessions=sessions,
        learn=learn,
        drafts=Drafts(lambda: services.require_tutor(), utc_now),
        auth=auth,
        auth_error=auth_error,
        tz=tz,
        now=utc_now,
        timezone_error=timezone_error,
    )
    return services
