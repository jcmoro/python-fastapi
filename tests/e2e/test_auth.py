from collections.abc import AsyncIterator, Callable
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from main import create_app
from tests.e2e.conftest import ADMIN_SECRET, ASKER_SECRET, CATALOG_SECRET
from tests.fakes.documents import FakeDocumentSearch
from tests.fakes.embedding_client import FakeEmbeddingClient
from tests.fakes.llm_client import FakeLLMClient

from contexts.assistant.domain.completion import Completion
from contexts.assistant.domain.retrieved_document import RetrievedDocument
from contexts.assistant.ui.dependencies import (
    get_document_search,
    get_embedding_client,
    get_llm_client,
)
from shared.infrastructure.auth.rate_limit import SlidingWindowRateLimiter
from shared.infrastructure.settings import get_settings

WIDGET = RetrievedDocument(
    product_id=uuid4(), content="SKU: W-1\nName: Blue widget\nPrice: 19.99 EUR", score=0.9
)
QUESTION = {"question": "What is a widget?"}
NEW_PRODUCT = {"sku": "AUTH-1", "name": "Widget", "price_cents": 1000, "currency": "EUR"}


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


AssistantFactory = Callable[[], tuple[AsyncClient, FakeLLMClient]]


@pytest_asyncio.fixture
async def assistant_app() -> AsyncIterator[Callable[..., tuple[AsyncClient, FakeLLMClient]]]:
    clients: list[AsyncClient] = []

    def _factory(
        limiter: SlidingWindowRateLimiter | None = None,
    ) -> tuple[AsyncClient, FakeLLMClient]:
        application = create_app()
        if limiter is not None:
            application.state.assistant_rate_limiter = limiter
        llm = FakeLLMClient(
            Completion(
                text="A widget.", model="claude-test", input_tokens=1, output_tokens=1, latency_ms=1
            )
        )
        search, embeddings = FakeDocumentSearch([WIDGET]), FakeEmbeddingClient()
        application.dependency_overrides[get_llm_client] = lambda: llm
        application.dependency_overrides[get_embedding_client] = lambda: embeddings
        application.dependency_overrides[get_document_search] = lambda: search
        client = AsyncClient(transport=ASGITransport(app=application), base_url="http://testserver")
        clients.append(client)
        return client, llm

    yield _factory
    for client in clients:
        await client.aclose()


async def _token(client: AsyncClient, client_id: str, secret: str, scope: str | None = None) -> str:
    form = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret}
    if scope is not None:
        form["scope"] = scope
    response = await client.post("/auth/token", data=form)
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestTokenEndpoint:
    async def test_issues_a_bearer_token_with_the_client_scopes(
        self, anonymous_client: AsyncClient
    ) -> None:
        response = await anonymous_client.post(
            "/auth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "e2e-catalog",
                "client_secret": CATALOG_SECRET,
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["token_type"] == "bearer"
        assert body["scope"] == "catalog:write"
        assert body["expires_in"] > 0
        assert response.headers["cache-control"] == "no-store"

    async def test_s3_a_wrong_secret_is_invalid_client_and_never_echoed(
        self, anonymous_client: AsyncClient
    ) -> None:
        response = await anonymous_client.post(
            "/auth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "e2e-catalog",
                "client_secret": "guessed-secret-123",
            },
        )

        assert response.status_code == 401
        assert response.json()["error"] == "invalid_client"
        assert "guessed-secret-123" not in response.text

    async def test_too_many_wrong_secrets_block_the_client_even_with_the_right_one(
        self, anonymous_client: AsyncClient
    ) -> None:
        wrong = {
            "grant_type": "client_credentials",
            "client_id": "e2e-catalog",
            "client_secret": "guessed-secret-123",
        }
        for _ in range(get_settings().auth_token_failures_per_minute):
            assert (await anonymous_client.post("/auth/token", data=wrong)).status_code == 401

        blocked = await anonymous_client.post(
            "/auth/token",
            data={**wrong, "client_secret": CATALOG_SECRET},
        )

        assert blocked.status_code == 429
        assert blocked.json()["error"] == "slow_down"
        assert int(blocked.headers["retry-after"]) > 0
        assert blocked.headers["cache-control"] == "no-store"

    async def test_failures_against_one_client_do_not_block_another(
        self, anonymous_client: AsyncClient
    ) -> None:
        wrong = {
            "grant_type": "client_credentials",
            "client_id": "e2e-catalog",
            "client_secret": "guessed-secret-123",
        }
        for _ in range(get_settings().auth_token_failures_per_minute + 1):
            await anonymous_client.post("/auth/token", data=wrong)

        assert await _token(
            anonymous_client, "e2e-asker", ASKER_SECRET
        )

    async def test_unknown_clients_are_always_invalid_client(
        self, anonymous_client: AsyncClient
    ) -> None:
        unknown = {"grant_type": "client_credentials", "client_id": "nobody", "client_secret": "x"}
        for _ in range(get_settings().auth_token_failures_per_minute + 1):
            response = await anonymous_client.post("/auth/token", data=unknown)
            assert response.status_code == 401

    async def test_rejects_other_grant_types(self, anonymous_client: AsyncClient) -> None:
        response = await anonymous_client.post(
            "/auth/token",
            data={"grant_type": "password", "client_id": "e2e-catalog", "client_secret": "x"},
        )

        assert response.status_code == 400
        assert response.json()["error"] == "unsupported_grant_type"

    async def test_rejects_a_scope_the_client_does_not_have(
        self, anonymous_client: AsyncClient
    ) -> None:
        response = await anonymous_client.post(
            "/auth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "e2e-catalog",
                "client_secret": CATALOG_SECRET,
                "scope": "assistant:ask",
            },
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_scope"

    async def test_without_a_signing_key_token_and_protected_routes_answer_503(
        self, anonymous_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("JWT_SECRET")
        get_settings.cache_clear()

        token = await anonymous_client.post(
            "/auth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "e2e-admin",
                "client_secret": ADMIN_SECRET,
            },
        )
        write = await anonymous_client.post("/products", json=NEW_PRODUCT)
        read = await anonymous_client.get("/products")

        assert token.status_code == 503
        assert write.status_code == 503
        assert read.status_code == 200


class TestCatalogWrites:
    async def test_s1_without_a_token_writes_are_401_and_reads_stay_open(
        self, anonymous_client: AsyncClient
    ) -> None:
        write = await anonymous_client.post("/products", json=NEW_PRODUCT)
        read = await anonymous_client.get("/products")
        health = await anonymous_client.get("/healthz")

        assert write.status_code == 401
        assert write.headers["www-authenticate"].startswith("Bearer")
        assert read.status_code == 200
        assert health.status_code == 200

    async def test_s1_a_token_without_catalog_write_is_403(
        self, anonymous_client: AsyncClient
    ) -> None:
        token = await _token(anonymous_client, "e2e-asker", ASKER_SECRET)

        response = await anonymous_client.post(
            "/products", json=NEW_PRODUCT, headers=_bearer(token)
        )

        assert response.status_code == 403
        assert "insufficient_scope" in response.headers["www-authenticate"]

    async def test_a_catalog_token_can_write(self, anonymous_client: AsyncClient) -> None:
        token = await _token(anonymous_client, "e2e-catalog", CATALOG_SECRET)

        response = await anonymous_client.post(
            "/products", json=NEW_PRODUCT, headers=_bearer(token)
        )

        assert response.status_code == 201

    async def test_s3_a_forged_token_is_401_and_never_echoed(
        self, anonymous_client: AsyncClient
    ) -> None:
        forged = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.forged-signature"

        response = await anonymous_client.post(
            "/products", json=NEW_PRODUCT, headers=_bearer(forged)
        )

        assert response.status_code == 401
        assert forged not in response.text
        assert "forged-signature" not in str(response.headers)


class TestAssistant:
    async def test_s1_without_a_token_it_is_401_and_claude_is_not_called(
        self, assistant_app: Callable[..., tuple[AsyncClient, FakeLLMClient]]
    ) -> None:
        client, llm = assistant_app()

        response = await client.post("/assistant/ask", json=QUESTION)

        assert response.status_code == 401
        assert llm.requests == []

    async def test_s1_a_catalog_only_token_is_403_and_claude_is_not_called(
        self, assistant_app: Callable[..., tuple[AsyncClient, FakeLLMClient]]
    ) -> None:
        client, llm = assistant_app()
        token = await _token(client, "e2e-catalog", CATALOG_SECRET)

        response = await client.post("/assistant/ask", json=QUESTION, headers=_bearer(token))

        assert response.status_code == 403
        assert llm.requests == []

    async def test_s2_over_the_limit_it_is_429_with_retry_after_and_claude_is_not_called(
        self, assistant_app: Callable[..., tuple[AsyncClient, FakeLLMClient]]
    ) -> None:
        clock = FakeClock()
        client, llm = assistant_app(SlidingWindowRateLimiter(limit=2, clock=clock))
        headers = _bearer(await _token(client, "e2e-asker", ASKER_SECRET))

        first = await client.post("/assistant/ask", json=QUESTION, headers=headers)
        second = await client.post("/assistant/ask", json=QUESTION, headers=headers)
        third = await client.post("/assistant/ask", json=QUESTION, headers=headers)

        assert [first.status_code, second.status_code, third.status_code] == [200, 200, 429]
        assert int(third.headers["retry-after"]) > 0
        assert len(llm.requests) == 2

        clock.now = 61.0
        fourth = await client.post("/assistant/ask", json=QUESTION, headers=headers)
        assert fourth.status_code == 200

    async def test_s6_a_new_token_for_the_same_client_does_not_reset_the_limit(
        self, assistant_app: Callable[..., tuple[AsyncClient, FakeLLMClient]]
    ) -> None:
        client, llm = assistant_app(SlidingWindowRateLimiter(limit=1, clock=FakeClock()))

        first = await client.post(
            "/assistant/ask",
            json=QUESTION,
            headers=_bearer(await _token(client, "e2e-asker", ASKER_SECRET)),
        )
        second = await client.post(
            "/assistant/ask",
            json=QUESTION,
            headers=_bearer(await _token(client, "e2e-asker", ASKER_SECRET)),
        )

        assert [first.status_code, second.status_code] == [200, 429]
        assert len(llm.requests) == 1


class TestContract:
    def test_s4_openapi_declares_the_client_credentials_scheme_and_protected_routes(self) -> None:
        spec = create_app().openapi()

        scheme = spec["components"]["securitySchemes"]["OAuth2ClientCredentials"]
        flow = scheme["flows"]["clientCredentials"]
        assert flow["tokenUrl"] == "/auth/token"
        assert set(flow["scopes"]) == {"catalog:write", "assistant:ask"}
        create = spec["paths"]["/products"]["post"]
        assert create["security"] == [{"OAuth2ClientCredentials": ["catalog:write"]}]
        assert {"401", "403"} <= set(create["responses"])
        ask = spec["paths"]["/assistant/ask"]["post"]
        assert ask["security"] == [{"OAuth2ClientCredentials": ["assistant:ask"]}]
        assert {"401", "403", "429"} <= set(ask["responses"])
        assert "security" not in spec["paths"]["/products"]["get"]
