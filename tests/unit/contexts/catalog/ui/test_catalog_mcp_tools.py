from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from mcp import Client
from mcp.server import MCPServer
from tests.fakes.product_repository import FakeProductRepository

from contexts.catalog.application.use_cases.get_product import GetProduct
from contexts.catalog.application.use_cases.list_products import ListProducts
from contexts.catalog.domain.product import Product
from contexts.catalog.ui.mcp.tools import register_catalog_tools


class BrokenProductRepository(FakeProductRepository):
    async def get(self, product_id: UUID) -> Product | None:
        raise RuntimeError("postgresql://user:secret@db")


def _server(repository: FakeProductRepository) -> MCPServer:
    @asynccontextmanager
    async def list_products_scope() -> AsyncIterator[ListProducts]:
        yield ListProducts(repository)

    @asynccontextmanager
    async def get_product_scope() -> AsyncIterator[GetProduct]:
        yield GetProduct(repository)

    server = MCPServer("test")
    register_catalog_tools(
        server, list_products_scope=list_products_scope, get_product_scope=get_product_scope
    )
    return server


async def test_lists_the_requested_page(
    repository: FakeProductRepository, make_product: Callable[..., Product]
) -> None:
    for _ in range(3):
        await repository.add(make_product())
    expected = await repository.list(limit=1, offset=1)

    async with Client(_server(repository)) as client:
        result = await client.call_tool("list_products", {"limit": 1, "offset": 1})

    assert result.structured_content is not None
    assert [p["id"] for p in result.structured_content["result"]] == [str(expected[0].id)]


@pytest.mark.parametrize(
    "arguments", [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"offset": 2**63}]
)
async def test_rejects_a_page_out_of_bounds(
    repository: FakeProductRepository, arguments: dict[str, int]
) -> None:
    async with Client(_server(repository)) as client:
        result = await client.call_tool("list_products", arguments)

    assert result.is_error


async def test_gets_a_product(
    repository: FakeProductRepository, make_product: Callable[..., Product]
) -> None:
    product = make_product(sku="W-1", price_cents=1999)
    await repository.add(product)

    async with Client(_server(repository)) as client:
        result = await client.call_tool("get_product", {"product_id": str(product.id)})

    assert result.structured_content is not None
    assert result.structured_content["sku"] == "W-1"
    assert result.structured_content["price_cents"] == 1999


async def test_explains_that_a_product_does_not_exist(repository: FakeProductRepository) -> None:
    missing_id = uuid4()

    async with Client(_server(repository)) as client:
        result = await client.call_tool("get_product", {"product_id": str(missing_id)})

    assert result.is_error
    assert f"product '{missing_id}' not found" in str(result.content)


async def test_does_not_leak_unexpected_errors() -> None:
    async with Client(_server(BrokenProductRepository())) as client:
        result = await client.call_tool("get_product", {"product_id": str(uuid4())})

    assert result.is_error
    assert "secret" not in str(result.content)
