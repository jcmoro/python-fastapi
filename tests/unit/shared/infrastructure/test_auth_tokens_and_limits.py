import jwt
import pytest
from pydantic import SecretStr

from shared.infrastructure.auth.clients import authenticate
from shared.infrastructure.auth.rate_limit import SlidingWindowRateLimiter
from shared.infrastructure.auth.tokens import InvalidTokenError, TokenService
from shared.infrastructure.settings import AuthClientSettings

CLIENT_SECRET = "secret-a-that-is-at-least-32-characters"
SECRET = "unit-signing-key-long-enough-for-hs256-and-for-the-hs512-forgery-test"


def _service(
    *, secret: str = SECRET, audience: str = "catalog-api", now: float = 1_000_000.0
) -> TokenService:
    return TokenService(
        secret=secret, issuer="catalog-api", audience=audience, ttl_s=900, clock=lambda: now
    )


class TestTokens:
    def test_an_issued_token_verifies_with_its_client_and_scopes(self) -> None:
        service = TokenService(
            secret=SECRET, issuer="catalog-api", audience="catalog-api", ttl_s=900
        )

        issued = service.issue("client-a", ["assistant:ask", "catalog:write"])
        principal = service.verify(issued.access_token)

        assert principal.client_id == "client-a"
        assert principal.scopes == frozenset({"assistant:ask", "catalog:write"})
        assert issued.expires_in == 900

    def test_s7_an_expired_token_is_rejected(self) -> None:
        issued = _service(now=1_000.0).issue("client-a", ["assistant:ask"])

        with pytest.raises(InvalidTokenError):
            _service().verify(issued.access_token)

    def test_s7_a_token_signed_with_another_key_is_rejected(self) -> None:
        issued = _service(secret="another-signing-key-that-is-long-enough!!").issue("a", [])
        current = TokenService(
            secret=SECRET, issuer="catalog-api", audience="catalog-api", ttl_s=900
        )

        with pytest.raises(InvalidTokenError):
            current.verify(issued.access_token)

    def test_s7_a_token_for_another_audience_is_rejected(self) -> None:
        issued = TokenService(
            secret=SECRET, issuer="catalog-api", audience="other-api", ttl_s=900
        ).issue("a", [])
        current = TokenService(
            secret=SECRET, issuer="catalog-api", audience="catalog-api", ttl_s=900
        )

        with pytest.raises(InvalidTokenError):
            current.verify(issued.access_token)

    @pytest.mark.parametrize("algorithm", ["HS512", "none"])
    def test_s7_a_token_with_another_algorithm_is_rejected(self, algorithm: str) -> None:
        claims = {
            "sub": "a",
            "scope": "catalog:write",
            "iss": "catalog-api",
            "aud": "catalog-api",
            "iat": 4_000_000_000,
            "exp": 4_000_000_900,
        }
        token = jwt.encode(claims, SECRET if algorithm != "none" else None, algorithm=algorithm)
        current = TokenService(
            secret=SECRET, issuer="catalog-api", audience="catalog-api", ttl_s=900
        )

        with pytest.raises(InvalidTokenError):
            current.verify(token)

    def test_s7_a_token_without_expiry_is_rejected(self) -> None:
        token = jwt.encode(
            {"sub": "a", "iss": "catalog-api", "aud": "catalog-api", "iat": 1},
            SECRET,
            algorithm="HS256",
        )
        current = TokenService(
            secret=SECRET, issuer="catalog-api", audience="catalog-api", ttl_s=900
        )

        with pytest.raises(InvalidTokenError):
            current.verify(token)


class TestRateLimit:
    def test_allows_the_limit_then_says_how_long_to_wait(self) -> None:
        now = [0.0]
        limiter = SlidingWindowRateLimiter(limit=2, window_s=60, clock=lambda: now[0])

        assert limiter.hit("a") is None
        assert limiter.hit("a") is None
        now[0] = 15.0
        assert limiter.hit("a") == 45

    def test_a_new_window_starts_after_the_old_one_ends(self) -> None:
        now = [0.0]
        limiter = SlidingWindowRateLimiter(limit=1, window_s=60, clock=lambda: now[0])

        assert limiter.hit("a") is None
        now[0] = 60.0
        assert limiter.hit("a") is None

    def test_no_more_than_the_limit_passes_in_any_window_not_even_at_its_edge(self) -> None:
        now = [0.0]
        limiter = SlidingWindowRateLimiter(limit=2, window_s=60, clock=lambda: now[0])

        assert limiter.hit("a") is None
        now[0] = 59.0
        assert limiter.hit("a") is None
        now[0] = 60.0
        assert limiter.hit("a") is None
        now[0] = 61.0
        assert limiter.hit("a") == 58

    def test_checking_the_wait_does_not_use_up_the_limit(self) -> None:
        limiter = SlidingWindowRateLimiter(limit=1, window_s=60, clock=lambda: 0.0)

        assert limiter.retry_after("a") is None
        assert limiter.retry_after("a") is None
        assert limiter.hit("a") is None
        assert limiter.retry_after("a") == 60

    def test_each_client_has_its_own_window(self) -> None:
        limiter = SlidingWindowRateLimiter(limit=1, window_s=60, clock=lambda: 0.0)

        assert limiter.hit("a") is None
        assert limiter.hit("b") is None
        assert limiter.hit("a") is not None

    def test_checking_an_unknown_client_stores_nothing(self) -> None:
        limiter = SlidingWindowRateLimiter(limit=1)

        assert limiter.retry_after("invented") is None
        assert limiter._hits == {}

    def test_checking_a_client_after_its_window_ends_forgets_it(self) -> None:
        now = [0.0]
        limiter = SlidingWindowRateLimiter(limit=1, window_s=60, clock=lambda: now[0])
        limiter.hit("a")
        now[0] = 60.0

        assert limiter.retry_after("a") is None
        assert limiter._hits == {}


class TestClients:
    CLIENTS = (
        AuthClientSettings(
            client_id="a", client_secret=SecretStr(CLIENT_SECRET), scopes=["catalog:write"]
        ),
    )

    def test_a_known_client_with_its_secret_is_authenticated(self) -> None:
        client = authenticate(self.CLIENTS, "a", CLIENT_SECRET)

        assert client is not None and client.client_id == "a"

    @pytest.mark.parametrize(
        ("client_id", "secret"), [("a", "wrong"), ("b", CLIENT_SECRET), ("a", "")]
    )
    def test_a_wrong_client_or_secret_is_not(self, client_id: str, secret: str) -> None:
        assert authenticate(self.CLIENTS, client_id, secret) is None
