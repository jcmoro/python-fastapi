import pytest
from tests.fakes.product_repository import FakeProductRepository


@pytest.fixture
def repository() -> FakeProductRepository:
    return FakeProductRepository()
