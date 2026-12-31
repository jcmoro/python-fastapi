from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from contexts.catalog.domain.exceptions import InvalidProductError

_MAX_SKU_LENGTH = 64
_MAX_NAME_LENGTH = 200
_CURRENCY_LENGTH = 3
_MAX_PRICE_CENTS = 2**31 - 1


@dataclass(frozen=True, slots=True)
class Product:
    id: UUID
    sku: str
    name: str
    price_cents: int
    currency: str
    created_at: datetime

    def __post_init__(self) -> None:
        _validate_text("sku", self.sku, _MAX_SKU_LENGTH)
        _validate_text("name", self.name, _MAX_NAME_LENGTH)
        _validate_price(self.price_cents)
        _validate_currency(self.currency)

    @classmethod
    def create(
        cls,
        *,
        sku: str,
        name: str,
        price_cents: int,
        currency: str = "EUR",
        product_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> Product:
        return cls(
            id=product_id or uuid4(),
            sku=sku.strip(),
            name=name.strip(),
            price_cents=price_cents,
            currency=currency.upper(),
            created_at=created_at or datetime.now(UTC),
        )

    def with_changes(
        self,
        *,
        name: str | None = None,
        price_cents: int | None = None,
        currency: str | None = None,
    ) -> Product:
        return replace(
            self,
            name=name.strip() if name is not None else self.name,
            price_cents=price_cents if price_cents is not None else self.price_cents,
            currency=currency.upper() if currency is not None else self.currency,
        )


def _validate_text(field: str, value: str, max_length: int) -> None:
    stripped = value.strip()
    if not stripped:
        raise InvalidProductError(f"{field} must not be empty")
    if len(stripped) > max_length:
        raise InvalidProductError(f"{field} must be at most {max_length} characters")
    if "\x00" in stripped:
        raise InvalidProductError(f"{field} must not contain NUL characters")


def _validate_price(value: int) -> None:
    if value < 0:
        raise InvalidProductError("price_cents must not be negative")
    if value > _MAX_PRICE_CENTS:
        raise InvalidProductError(f"price_cents must be at most {_MAX_PRICE_CENTS}")


def _validate_currency(value: str) -> None:
    if len(value) != _CURRENCY_LENGTH or not value.isalpha():
        raise InvalidProductError("currency must be a 3-letter ISO 4217 code")
