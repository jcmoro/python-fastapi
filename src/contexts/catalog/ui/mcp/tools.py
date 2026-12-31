from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Annotated
from uuid import UUID

from mcp.server import MCPServer
from pydantic import Field

from contexts.catalog.application.dtos import (
    DEFAULT_PAGE_SIZE,
    MAX_OFFSET,
    MAX_PAGE_SIZE,
    ListProductsQuery,
)
from contexts.catalog.application.use_cases.get_product import GetProduct
from contexts.catalog.application.use_cases.list_products import ListProducts
from contexts.catalog.ui.schemas import ProductResponse
from shared.infrastructure.mcp import READ_ONLY, domain_errors_as_tool_errors


def register_catalog_tools(
    server: MCPServer,
    *,
    list_products_scope: Callable[[], AbstractAsyncContextManager[ListProducts]],
    get_product_scope: Callable[[], AbstractAsyncContextManager[GetProduct]],
) -> None:
    @server.tool(
        name="list_products",
        description="List catalog products ordered by creation time, one page at a time.",
        annotations=READ_ONLY,
    )
    async def list_products_tool(
        limit: Annotated[
            int, Field(ge=1, le=MAX_PAGE_SIZE, description="Maximum products to return.")
        ] = DEFAULT_PAGE_SIZE,
        offset: Annotated[
            int, Field(ge=0, le=MAX_OFFSET, description="Products to skip.")
        ] = 0,
    ) -> list[ProductResponse]:
        async with list_products_scope() as list_products:
            dtos = await list_products.execute(ListProductsQuery(limit=limit, offset=offset))
        return [ProductResponse.from_dto(dto) for dto in dtos]

    @server.tool(
        name="get_product",
        description="Get the current data of one catalog product by its id.",
        annotations=READ_ONLY,
    )
    async def get_product_tool(
        product_id: Annotated[UUID, Field(description="Product id, not its SKU.")],
    ) -> ProductResponse:
        with domain_errors_as_tool_errors():
            async with get_product_scope() as get_product:
                dto = await get_product.execute(product_id)
        return ProductResponse.from_dto(dto)
