"""Checking the login token Supabase Auth gives the browser."""

from dataclasses import dataclass
from uuid import UUID

import jwt

from ebb.config import ConfigError, Settings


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
        try:
            alg = jwt.get_unverified_header(token).get("alg")
            if alg == "HS256" and self._secret:
                key: object = self._secret
            elif alg in ("ES256", "RS256") and self._jwks:
                key = self._jwks.get_signing_key_from_jwt(token).key
            else:
                raise NotSignedIn(f"unexpected token algorithm {alg!r}")
            claims = jwt.decode(
                token,
                key,  # type: ignore[arg-type]
                algorithms=[alg],
                audience="authenticated",
                issuer=self.issuer,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
            user_id = UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            raise NotSignedIn(str(error)) from error
        email = claims.get("email")
        email = email if isinstance(email, str) else None
        metadata = claims.get("user_metadata")
        verified = isinstance(metadata, dict) and metadata.get("email_verified") is True
        admin = bool(email and verified and email.lower() in self._admin_emails)
        return User(id=user_id, email=email, admin=admin)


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
        jwks=jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", cache_keys=True),
        admin_emails=admins,
    )
