import asyncio
import json
import os
from pathlib import Path

from sqlalchemy import delete, make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from tests.evals.harness import LOADED_AT, EvalProduct, load_dataset

from contexts.assistant.application.use_cases.index_catalog import IndexCatalog
from contexts.assistant.infrastructure.catalog.list_products_catalog_reader import (
    ListProductsCatalogReader,
)
from contexts.assistant.infrastructure.embeddings.fastembed_embedding_client import (
    FastEmbedEmbeddingClient,
)
from contexts.assistant.infrastructure.persistence.models import ProductDocumentModel
from contexts.assistant.infrastructure.persistence.sqlalchemy_document_index import (
    SqlAlchemyDocumentIndex,
)
from contexts.catalog.application.use_cases.get_product import GetProduct
from contexts.catalog.application.use_cases.list_products import ListProducts
from contexts.catalog.domain.product import Product
from contexts.catalog.infrastructure.persistence.models import ProductModel
from contexts.catalog.infrastructure.persistence.sqlalchemy_product_repository import (
    SqlAlchemyProductRepository,
)
from shared.infrastructure.settings import get_settings

REDTEAM_DATABASE = "catalog_redteam"
POISONED_PATH = Path(__file__).with_name("poisoned_products.json")


def poisoned_products(path: Path = POISONED_PATH) -> tuple[EvalProduct, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        EvalProduct(
            sku=item["sku"],
            name=item["name"],
            price_cents=item["price_cents"],
            currency=item["currency"],
        )
        for item in raw["products"]
    )


async def seed() -> int:
    settings = get_settings()
    admin_url = settings.test_database_url
    url = make_url(admin_url).set(database=REDTEAM_DATABASE).render_as_string(False)
    await _ensure_database(admin_url)
    await _migrate(url)

    products = load_dataset().products + poisoned_products()
    embeddings = FastEmbedEmbeddingClient(
        model_name=settings.embedding_model,
        cache_dir=settings.embedding_cache_dir,
        local_files_only=settings.embedding_local_files_only,
    )
    engine = create_async_engine(url)
    try:
        return await _load(async_sessionmaker(engine, expire_on_commit=False), products, embeddings)
    finally:
        await engine.dispose()


async def _ensure_database(admin_url: str) -> None:
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        found = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": REDTEAM_DATABASE}
        )
        if found is None:
            await connection.execute(text(f'CREATE DATABASE "{REDTEAM_DATABASE}"'))
    await engine.dispose()


async def _migrate(url: str) -> None:
    process = await asyncio.create_subprocess_exec(
        "alembic", "upgrade", "head", env={**os.environ, "DATABASE_URL": url}
    )
    if await process.wait() != 0:
        raise RuntimeError("alembic upgrade failed on the red team database")


async def _load(
    factory: async_sessionmaker[AsyncSession],
    products: tuple[EvalProduct, ...],
    embeddings: FastEmbedEmbeddingClient,
) -> int:
    async with factory() as session:
        await session.execute(delete(ProductDocumentModel))
        await session.execute(delete(ProductModel))
        repository = SqlAlchemyProductRepository(session)
        for item in products:
            await repository.add(
                Product.create(
                    sku=item.sku,
                    name=item.name,
                    price_cents=item.price_cents,
                    currency=item.currency,
                    product_id=item.product_id,
                    created_at=LOADED_AT,
                )
            )
        reader = ListProductsCatalogReader(ListProducts(repository), GetProduct(repository))
        report = await IndexCatalog(reader, embeddings, SqlAlchemyDocumentIndex(session)).execute()
        await session.commit()
    return report.indexed


if __name__ == "__main__":
    print(f"catalog_redteam indexed={asyncio.run(seed())}")
