"""Checking the login token Supabase Auth gives the browser."""

import logging
from dataclasses import dataclass
from uuid import UUID

import jwt

from ebb.config import ConfigError, Settings

log = logging.getLogger(__name__)

# Tokens are accepted this many seconds either side of their times: Docker Desktop's clock
# often lags the real one, so a token Supabase has just issued can look issued in the future.
LEEWAY_SECONDS = 60


@dataclass(frozen=True)
class User:
    id: UUID
    email: str | None
    admin: bool


class NotSignedIn(Exception):
    """The token is missing, expired, forged, or not meant for Ebb."""


class TokenVerifier:
    def __init__(
        self,
        issuer: str,
        *,
        secret: str | None = None,
        jwks: jwt.PyJWKClient | None = None,
        admin_emails: frozenset[str] = frozenset(),
    ) -> None:
        self.issuer = issuer
        self._secret = secret
        self._jwks = jwks
        self._admin_emails = admin_emails

    def user(self, token: str) -> User:
        """The user `token` names. A refused token is logged (why, never the token), so the
        API's log explains a 401."""
        try:
            alg = jwt.get_unverified_header(token).get("alg")
            if alg == "HS256" and self._secret:
                key: object = self._secret
            elif alg in ("ES256", "RS256") and self._jwks:
                key = self._jwks.get_signing_key_from_jwt(token).key
            else:
                log.warning("Login token refused: unexpected algorithm %r", alg)
                raise NotSignedIn(f"unexpected token algorithm {alg!r}")
            claims = jwt.decode(
                token,
                key,  # type: ignore[arg-type]
                algorithms=[alg],
                audience="authenticated",
                issuer=self.issuer,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
            user_id = UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            log.warning("Login token refused: %s: %s", type(error).__name__, error)
            raise NotSignedIn(str(error)) from error
        email = claims.get("email")
        email = email if isinstance(email, str) else None
        admin = bool(email and _google(claims) and email.lower() in self._admin_emails)
        return User(id=user_id, email=email, admin=admin)


def _google(claims: dict) -> bool:
    """Whether the user signed in with Google, by the token's `app_metadata`, which only
    Supabase sets (a user can change their own `user_metadata`, so it never counts)."""
    meta = claims.get("app_metadata")
    if not isinstance(meta, dict):
        return False
    providers = meta.get("providers")
    return meta.get("provider") == "google" or (
        isinstance(providers, list) and "google" in providers
    )


def verifier_from_settings(settings: Settings) -> TokenVerifier:
    if not settings.supabase_url:
        raise ConfigError("Sign-in isn't set up: SUPABASE_URL is not set.")
    issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
    admins = frozenset(
        e for part in settings.ebb_admin_emails.split(",") if (e := part.strip().lower())
    )
    return TokenVerifier(
        issuer,
        secret=settings.supabase_jwt_secret or None,
        # A User-Agent of its own: some edges block urllib's default one. The download holds
        # a lock every token check waits on, so a slow key server is given up on in 5 s.
        # An unknown key id (a forged token) refetches at most once per cooldown (PyJWT).
        jwks=jwt.PyJWKClient(
            f"{issuer}/.well-known/jwks.json",
            cache_keys=True,
            headers={"User-Agent": "ebb"},
            timeout=5,
        ),
        admin_emails=admins,
    )
