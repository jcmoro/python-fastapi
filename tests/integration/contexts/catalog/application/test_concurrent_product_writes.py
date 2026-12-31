import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from contexts.catalog.application.dtos import UpdateProductCommand
from contexts.catalog.application.use_cases.delete_product import DeleteProduct
from contexts.catalog.application.use_cases.update_product import UpdateProduct
from contexts.catalog.domain.exceptions import ProductNotFoundError
from contexts.catalog.domain.product import Product
from contexts.catalog.infrastructure.persistence.sqlalchemy_product_repository import (
    SqlAlchemyProductRepository,
)

OVERLAP_S = 0.5
DEADLINE_S = 10


class InterruptedRepository(SqlAlchemyProductRepository):
    interruption: asyncio.Task[None]

    def __init__(self, session: AsyncSession, write: Coroutine[object, object, None]) -> None:
        super().__init__(session)
        self._write = write

    async def update(self, product: Product) -> None:
        self.interruption = asyncio.create_task(self._write)
        await asyncio.wait([self.interruption], timeout=OVERLAP_S)
        await super().update(product)


@pytest_asyncio.fixture
async def stored_product(
    db_engine: AsyncEngine, make_product: Callable[..., Product]
) -> AsyncIterator[Product]:
    product = make_product(sku="SKU-CONCURRENT", name="Widget", price_cents=100)
    async with async_sessionmaker(db_engine).begin() as session:
        await SqlAlchemyProductRepository(session).add(product)
    try:
        yield product
    finally:
        async with async_sessionmaker(db_engine).begin() as session:
            await SqlAlchemyProductRepository(session).delete(product.id)


async def _delete_and_commit(engine: AsyncEngine, product: Product) -> None:
    async with async_sessionmaker(engine).begin() as session:
        await DeleteProduct(SqlAlchemyProductRepository(session)).execute(product.id)


async def _update_and_commit(engine: AsyncEngine, command: UpdateProductCommand) -> None:
    async with async_sessionmaker(engine).begin() as session:
        await UpdateProduct(SqlAlchemyProductRepository(session)).execute(command)


async def test_two_updates_of_different_fields_keep_both_changes(
    db_engine: AsyncEngine, stored_product: Product
) -> None:
    rename = UpdateProductCommand(product_id=stored_product.id, name="Gadget")
    reprice = UpdateProductCommand(product_id=stored_product.id, price_cents=500)

    async with async_sessionmaker(db_engine).begin() as session:
        repository = InterruptedRepository(session, _update_and_commit(db_engine, rename))
        await UpdateProduct(repository).execute(reprice)
    await asyncio.wait_for(repository.interruption, DEADLINE_S)

    async with AsyncSession(db_engine) as session:
        stored = await SqlAlchemyProductRepository(session).get(stored_product.id)
    assert stored is not None
    assert (stored.name, stored.price_cents) == ("Gadget", 500)


async def _run_while_being_deleted(
    engine: AsyncEngine, product: Product, write: Coroutine[object, object, None]
) -> None:
    async with async_sessionmaker(engine).begin() as session:
        await DeleteProduct(SqlAlchemyProductRepository(session)).execute(product.id)
        writing = asyncio.create_task(write)
        await asyncio.wait([writing], timeout=OVERLAP_S)
    await asyncio.wait_for(writing, DEADLINE_S)


async def test_updating_a_product_that_is_being_deleted_is_not_found(
    db_engine: AsyncEngine, stored_product: Product
) -> None:
    command = UpdateProductCommand(product_id=stored_product.id, name="Gadget")

    with pytest.raises(ProductNotFoundError):
        await _run_while_being_deleted(
            db_engine, stored_product, _update_and_commit(db_engine, command)
        )


async def test_deleting_a_product_that_is_being_deleted_is_not_found(
    db_engine: AsyncEngine, stored_product: Product
) -> None:
    with pytest.raises(ProductNotFoundError):
        await _run_while_being_deleted(
            db_engine, stored_product, _delete_and_commit(db_engine, stored_product)
        )
