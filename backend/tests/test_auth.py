"""Login-token verification: HS256 with a shared secret, ES256 through a JWKS."""

import logging
import time
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from ebb.api.auth import NotSignedIn, TokenVerifier, User, verifier_from_settings
from ebb.config import ConfigError, Settings

ISSUER = "https://proj.supabase.co/auth/v1"
SECRET = "test-secret-test-secret-test-secret"
EC_KEY = ec.generate_private_key(ec.SECP256R1())
PUBLIC_JWK = jwt.algorithms.ECAlgorithm.to_jwk(EC_KEY.public_key(), as_dict=True)


class StubJWKS(jwt.PyJWKClient):
    def __init__(self) -> None:
        super().__init__("https://unused.invalid/jwks.json")

    def get_signing_key_from_jwt(self, token: str):
        return jwt.PyJWK.from_dict(PUBLIC_JWK | {"alg": "ES256"})


def claims(**over) -> dict:
    base = {
        "sub": str(uuid4()),
        "aud": "authenticated",
        "iss": ISSUER,
        "exp": int(time.time()) + 3600,
        "email": "owner@mail.com",
        "app_metadata": {"provider": "google", "providers": ["google"]},
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def hs256(payload: dict, secret: str = SECRET) -> str:
    return jwt.encode(payload, secret, algorithm="HS256")


def es256(payload: dict, kid: str | None = None) -> str:
    return jwt.encode(payload, EC_KEY, algorithm="ES256", headers={"kid": kid} if kid else None)


def hosted_verifier() -> TokenVerifier:
    """The verifier a hosted Supabase project gets: keys from its JWKS, no shared secret."""
    return verifier_from_settings(Settings(_env_file=None, supabase_url="https://proj.supabase.co"))


def test_hs256_token_gives_the_user():
    payload = claims()
    user = TokenVerifier(ISSUER, secret=SECRET).user(hs256(payload))
    assert user == User(id=UUID(payload["sub"]), email="owner@mail.com", admin=False)


def test_es256_token_via_jwks_gives_the_user():
    payload = claims()
    user = TokenVerifier(ISSUER, jwks=StubJWKS()).user(es256(payload))
    assert user == User(id=UUID(payload["sub"]), email="owner@mail.com", admin=False)


def test_admin_needs_a_listed_email_signed_in_with_google():
    verifier = TokenVerifier(ISSUER, secret=SECRET, admin_emails=frozenset({"owner@mail.com"}))
    assert verifier.user(hs256(claims())).admin is True
    assert verifier.user(hs256(claims(email="Owner@Mail.com"))).admin is True
    linked = {"provider": "email", "providers": ["email", "google"]}
    assert verifier.user(hs256(claims(app_metadata=linked))).admin is True
    assert verifier.user(hs256(claims(email="other@mail.com"))).admin is False


@pytest.mark.parametrize(
    "app_metadata",
    [
        {"provider": "email", "providers": ["email"]},
        {"provider": "email"},
        {},
        None,
        "google",
        {"provider": "github", "providers": "google"},
    ],
)
def test_admin_is_refused_without_a_google_sign_in(app_metadata):
    verifier = TokenVerifier(ISSUER, secret=SECRET, admin_emails=frozenset({"owner@mail.com"}))
    assert verifier.user(hs256(claims(app_metadata=app_metadata))).admin is False


def test_user_metadata_cannot_make_an_admin():
    """Any signed-in user can set their own user_metadata, so it never counts."""
    verifier = TokenVerifier(ISSUER, secret=SECRET, admin_emails=frozenset({"owner@mail.com"}))
    token = hs256(
        claims(app_metadata={"provider": "email"}, user_metadata={"email_verified": True})
    )
    assert verifier.user(token).admin is False


def test_a_token_issued_by_a_clock_slightly_ahead_is_accepted():
    payload = claims(iat=int(time.time()) + 30)
    user = TokenVerifier(ISSUER, secret=SECRET).user(hs256(payload))
    assert user.id == UUID(payload["sub"])


def test_a_refused_token_is_logged_with_why_but_not_the_token(caplog):
    token = hs256(claims(exp=int(time.time()) - 3600))
    with caplog.at_level(logging.WARNING, logger="ebb.api.auth"), pytest.raises(NotSignedIn):
        TokenVerifier(ISSUER, secret=SECRET).user(token)
    [warning] = caplog.records
    assert warning.levelno == logging.WARNING
    assert "ExpiredSignatureError" in warning.getMessage()
    assert token not in warning.getMessage()


def test_an_unexpected_algorithm_is_logged(caplog):
    with caplog.at_level(logging.WARNING, logger="ebb.api.auth"), pytest.raises(NotSignedIn):
        TokenVerifier(ISSUER, jwks=StubJWKS()).user(hs256(claims()))
    [warning] = caplog.records
    assert "HS256" in warning.getMessage()


def _unsigned(payload: dict) -> str:
    return jwt.encode(payload, None, algorithm="none")


@pytest.mark.parametrize(
    "token",
    [
        hs256(claims(exp=int(time.time()) - 3600)),
        hs256(claims(), secret="another-secret-another-secret-123"),
        hs256(claims(aud="anon")),
        hs256(claims(iss="https://evil.example/auth/v1")),
        hs256(claims(sub=None)),
        hs256(claims(sub="not-a-uuid")),
        _unsigned(claims()),
        "garbage",
    ],
    ids=[
        "expired-an-hour-ago",
        "wrong-secret",
        "wrong-aud",
        "wrong-iss",
        "no-sub",
        "bad-sub",
        "alg-none",
        "garbage",
    ],
)
def test_bad_tokens_are_refused(token):
    with pytest.raises(NotSignedIn):
        TokenVerifier(ISSUER, secret=SECRET, jwks=StubJWKS()).user(token)


def test_hs256_token_is_refused_when_only_jwks_is_configured():
    with pytest.raises(NotSignedIn):
        TokenVerifier(ISSUER, jwks=StubJWKS()).user(hs256(claims()))


def test_verifier_from_settings_needs_the_supabase_url():
    with pytest.raises(ConfigError) as error:
        verifier_from_settings(Settings(_env_file=None, supabase_url=None))
    assert str(error.value) == "Sign-in isn't set up: SUPABASE_URL is not set."
    verifier = verifier_from_settings(
        Settings(
            _env_file=None,
            supabase_url="https://proj.supabase.co/",
            supabase_jwt_secret=SECRET,
            ebb_admin_emails=" Owner@Mail.com, ,b@x.io",
        )
    )
    assert verifier.user(hs256(claims())).admin is True
    assert verifier.issuer == ISSUER


def test_verifier_from_settings_names_itself_and_gives_up_on_a_slow_key_server():
    """Some edges block urllib's default User-Agent. The key download holds a lock every
    sign-in check waits on, so PyJWT's default 30 s would stall every request."""
    jwks = hosted_verifier()._jwks
    assert jwks is not None
    assert jwks.headers == {"User-Agent": "ebb"}
    assert jwks.timeout <= 5


def test_forged_tokens_with_unknown_key_ids_do_not_refetch_the_keys(monkeypatch):
    """A stranger can't make the API download Supabase's keys on every request (PyJWT's
    refetch cooldown, which Ebb relies on: this guards it across PyJWT upgrades)."""
    import io
    import json

    from jwt import jwks_client

    fetches = []
    body = json.dumps({"keys": [PUBLIC_JWK | {"kid": "real", "alg": "ES256", "use": "sig"}]})

    class FakeOpener:
        def open(self, request, timeout):
            fetches.append(request.full_url)
            return io.BytesIO(body.encode())

    monkeypatch.setattr(jwks_client.urllib.request, "build_opener", lambda *_: FakeOpener())
    verifier = hosted_verifier()
    assert verifier.user(es256(claims(), kid="real")).email == "owner@mail.com"
    for _ in range(20):
        with pytest.raises(NotSignedIn):
            verifier.user(es256(claims(), kid=str(uuid4())))
    assert len(fetches) == 1
