from typing import Annotated

from mcp.server import MCPServer
from pydantic import Field

from contexts.assistant.application.dtos import SearchProductsQuery
from contexts.assistant.application.use_cases.search_products import SearchProducts
from contexts.assistant.ui.schemas import SourceResponse
from shared.infrastructure.mcp import READ_ONLY, domain_errors_as_tool_errors
from shared.infrastructure.settings import HNSW_MAX_RESULTS


def register_assistant_tools(server: MCPServer, search_products: SearchProducts) -> None:
    @server.tool(
        name="search_products",
        description=(
            "Search the product catalog by meaning, most similar first. Always returns the "
            "closest products, even if none is a good match: check the score. The index can lag "
            "behind the catalog; use get_product for current data."
        ),
        annotations=READ_ONLY,
    )
    async def search_products_tool(
        question: Annotated[
            str,
            Field(
                min_length=1, max_length=1000, description="What to look for, in natural language."
            ),
        ],
        limit: Annotated[
            int, Field(ge=1, le=HNSW_MAX_RESULTS, description="Maximum products to return.")
        ] = 5,
    ) -> list[SourceResponse]:
        with domain_errors_as_tool_errors():
            sources = await search_products.execute(
                SearchProductsQuery(question=question, limit=limit)
            )
        return [SourceResponse.from_dto(source) for source in sources]
