from uuid import uuid4

import pytest
from tests.fakes.documents import FakeDocumentSearch
from tests.fakes.embedding_client import FakeEmbeddingClient

from contexts.assistant.application.dtos import SearchProductsQuery, SourceDTO
from contexts.assistant.application.use_cases.search_products import SearchProducts
from contexts.assistant.domain.exceptions import InvalidQuestionError
from contexts.assistant.domain.retrieved_document import RetrievedDocument

VECTOR = [0.0, 1.0, 0.0]
WIDGET = RetrievedDocument(product_id=uuid4(), content="Name: Blue widget", score=0.91)
GADGET = RetrievedDocument(product_id=uuid4(), content="Name: Gadget", score=0.42)


class TestExecute:
    async def test_embeds_the_stripped_question_and_returns_the_closest_products(self) -> None:
        search = FakeDocumentSearch([WIDGET, GADGET])
        use_case = SearchProducts(FakeEmbeddingClient({"widget": VECTOR}), search)

        result = await use_case.execute(SearchProductsQuery(question="  widget ", limit=1))

        assert search.calls == [(VECTOR, 1)]
        assert result == (SourceDTO.from_retrieved(WIDGET),)

    async def test_returns_nothing_when_the_index_is_empty(self) -> None:
        use_case = SearchProducts(FakeEmbeddingClient(), FakeDocumentSearch())

        assert await use_case.execute(SearchProductsQuery(question="widget", limit=5)) == ()

    async def test_rejects_a_blank_question_before_embedding(self) -> None:
        embeddings = FakeEmbeddingClient()
        use_case = SearchProducts(embeddings, FakeDocumentSearch())

        with pytest.raises(InvalidQuestionError):
            await use_case.execute(SearchProductsQuery(question="   ", limit=5))

        assert embeddings.calls == []
