from collections.abc import AsyncIterator

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from shared.infrastructure.database import get_session


async def test_a_failed_commit_is_not_reported_as_success(
    app: FastAPI, db_session: AsyncSession, bearer_headers: dict[str, str]
) -> None:
    async def session_whose_commit_fails() -> AsyncIterator[AsyncSession]:
        yield db_session
        raise ConnectionError("connection lost during commit")

    app.dependency_overrides[get_session] = session_whose_commit_fails
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with AsyncClient(
        transport=transport, base_url="http://testserver", headers=bearer_headers
    ) as client:
        response = await client.post(
            "/products", json={"sku": "SKU-LOST", "name": "Widget", "price_cents": 100}
        )

    assert response.status_code == 500
