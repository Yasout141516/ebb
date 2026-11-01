"""Login-token verification: HS256 with a shared secret, ES256 through a JWKS."""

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


class StubJWKS(jwt.PyJWKClient):
    def __init__(self) -> None:
        super().__init__("https://unused.invalid/jwks.json")

    def get_signing_key_from_jwt(self, token: str):
        return jwt.PyJWK.from_dict(
            jwt.algorithms.ECAlgorithm.to_jwk(EC_KEY.public_key(), as_dict=True) | {"alg": "ES256"}
        )


def claims(**over) -> dict:
    base = {
        "sub": str(uuid4()),
        "aud": "authenticated",
        "iss": ISSUER,
        "exp": int(time.time()) + 3600,
        "email": "owner@mail.com",
        "user_metadata": {"email_verified": True},
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def hs256(payload: dict, secret: str = SECRET) -> str:
    return jwt.encode(payload, secret, algorithm="HS256")


def es256(payload: dict) -> str:
    return jwt.encode(payload, EC_KEY, algorithm="ES256")


def test_hs256_token_gives_the_user():
    payload = claims()
    user = TokenVerifier(ISSUER, secret=SECRET).user(hs256(payload))
    assert user == User(id=UUID(payload["sub"]), email="owner@mail.com", admin=False)


def test_es256_token_via_jwks_gives_the_user():
    payload = claims()
    user = TokenVerifier(ISSUER, jwks=StubJWKS()).user(es256(payload))
    assert user == User(id=UUID(payload["sub"]), email="owner@mail.com", admin=False)


def test_admin_needs_a_listed_verified_email():
    verifier = TokenVerifier(ISSUER, secret=SECRET, admin_emails=frozenset({"owner@mail.com"}))
    assert verifier.user(hs256(claims())).admin is True
    assert verifier.user(hs256(claims(email="Owner@Mail.com"))).admin is True
    assert verifier.user(hs256(claims(user_metadata={"email_verified": False}))).admin is False
    assert verifier.user(hs256(claims(user_metadata={}))).admin is False
    assert verifier.user(hs256(claims(user_metadata=None))).admin is False
    assert verifier.user(hs256(claims(email="other@mail.com"))).admin is False


def _unsigned(payload: dict) -> str:
    return jwt.encode(payload, None, algorithm="none")


@pytest.mark.parametrize(
    "token",
    [
        hs256(claims(exp=int(time.time()) - 10)),
        hs256(claims(), secret="another-secret-another-secret-123"),
        hs256(claims(aud="anon")),
        hs256(claims(iss="https://evil.example/auth/v1")),
        hs256(claims(sub=None)),
        hs256(claims(sub="not-a-uuid")),
        _unsigned(claims()),
        "garbage",
    ],
    ids=[
        "expired",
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
