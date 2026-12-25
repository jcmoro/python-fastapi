import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from main import create_app
from sqlalchemy.ext.asyncio import AsyncSession

from contexts.catalog.domain.product import Product
from contexts.catalog.infrastructure.persistence.sqlalchemy_product_repository import (
    SqlAlchemyProductRepository,
)
from shared.infrastructure.auth.dependencies import token_service_from
from shared.infrastructure.database import get_session
from shared.infrastructure.settings import get_settings

E2E_JWT_SECRET = "e2e-signing-key-that-is-long-enough-for-hs256"
ADMIN_SECRET = "e2e-admin-secret-at-least-32-characters"
CATALOG_SECRET = "e2e-catalog-secret-at-least-32-characters"
ASKER_SECRET = "e2e-asker-secret-at-least-32-characters"
E2E_CLIENTS = [
    {
        "client_id": "e2e-admin",
        "client_secret": ADMIN_SECRET,
        "scopes": ["catalog:write", "assistant:ask"],
    },
    {"client_id": "e2e-catalog", "client_secret": CATALOG_SECRET, "scopes": ["catalog:write"]},
    {"client_id": "e2e-asker", "client_secret": ASKER_SECRET, "scopes": ["assistant:ask"]},
]


@pytest.fixture(autouse=True)
def auth_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("JWT_SECRET", E2E_JWT_SECRET)
    monkeypatch.setenv("AUTH_CLIENTS", json.dumps(E2E_CLIENTS))
    monkeypatch.setenv("ASSISTANT_RATE_LIMIT_PER_MINUTE", "1000")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def bearer_headers(auth_settings: None) -> dict[str, str]:
    issued = token_service_from(get_settings()).issue(
        "e2e-admin", ["catalog:write", "assistant:ask"]
    )
    return {"Authorization": f"Bearer {issued.access_token}"}


@pytest_asyncio.fixture
async def app(db_session: AsyncSession) -> FastAPI:
    """FastAPI app whose ``get_session`` dependency yields the test's transactional session."""
    application = create_app()

    async def get_session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    application.dependency_overrides[get_session] = get_session_override
    return application


@pytest_asyncio.fixture
async def async_client(app: FastAPI, bearer_headers: dict[str, str]) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://testserver", headers=bearer_headers
    ) as client:
        yield client


@pytest_asyncio.fixture
async def anonymous_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client


@pytest_asyncio.fixture
async def add_product(
    db_session: AsyncSession,
    make_product: Callable[..., Product],
) -> Callable[..., Awaitable[Product]]:
    """Factory that persists a Product via the real adapter on the test session."""
    repository = SqlAlchemyProductRepository(db_session)

    async def _add(**kwargs: Any) -> Product:
        product = make_product(**kwargs)
        await repository.add(product)
        return product

    return _add


@pytest_asyncio.fixture
async def seeded_products(
    add_product: Callable[..., Awaitable[Product]],
) -> list[Product]:
    """Five persisted products in creation order. For list/pagination tests."""
    return [await add_product() for _ in range(5)]
