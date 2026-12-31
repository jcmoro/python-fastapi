from abc import ABC, abstractmethod
from uuid import UUID

from contexts.catalog.domain.product import Product


class ProductRepository(ABC):
    @abstractmethod
    async def add(self, product: Product) -> None:
        """Raises DuplicateSkuError if another product already holds the SKU."""

    @abstractmethod
    async def get(self, product_id: UUID) -> Product | None: ...

    @abstractmethod
    async def get_for_update(self, product_id: UUID) -> Product | None:
        """Waits for other writers of the product and blocks them until the transaction ends."""

    @abstractmethod
    async def list(self, *, limit: int, offset: int) -> list[Product]: ...

    @abstractmethod
    async def update(self, product: Product) -> None: ...

    @abstractmethod
    async def delete(self, product_id: UUID) -> None: ...
